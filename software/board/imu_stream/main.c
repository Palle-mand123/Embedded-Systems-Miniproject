/*
 * IMU stream: sends every sample that imu_reader.vhd stores in BRAM to the PC.
 * PS UART0 over the USB cable, 115200 baud, 8N1.
 *
 * Lines (XX = XOR of all characters before the '*', as two hex digits):
 *   D,seq,t_us,ax,ay,az,gx,gy,gz,temp*XX           one per sample, raw counts
 *   S,who,running,ctrl,restarts,head,lost*XX       status, about once per second
 *     who and ctrl are hex, ctrl = CTRL1_XL CTRL2_G CTRL3_C CTRL4_C as read back.
 *     lost = samples overwritten in BRAM before this program could send them.
 *
 * One D line is at most 81 characters. At 104 samples/s that is at most 8.4 kB/s,
 * and the UART carries 11.5 kB/s. The BRAM ring holds 128 samples (1.2 s).
 */

#include "sleep.h"
#include "xil_io.h"
#include "xil_printf.h"
#include "xil_types.h"

/* From the Vivado Address Editor. The XBram driver reported 0 for this address
   in Assignment 1, so it is set here directly. */
#define BRAM_BASE   0x40000000U
#define WORD(i)     Xil_In32(BRAM_BASE + 4U * (u32)(i))

/* Must match imu_reader.vhd */
#define MAGIC       0x494D5532U
#define W_MAGIC     0
#define W_HEAD      1
#define W_STATUS    2
#define W_CTRL      3
#define W_RESTARTS  4
#define W_RING      1024
#define RING_SIZE   128U
#define REC_WORDS   8U

#define STATUS_EVERY_SAMPLES 104U
#define STATUS_EVERY_MS      1000U

static char line[96];
static u32 len;

static void put_char(char c) { line[len++] = c; }

static void put_u32(u32 v)
{
	char digits[10];
	int n = 0;

	do {
		digits[n++] = (char)('0' + v % 10U);
		v /= 10U;
	} while (v != 0U);
	while (n > 0)
		put_char(digits[--n]);
}

static void put_s16(s16 v)
{
	s32 x = v;

	if (x < 0) {
		put_char('-');
		x = -x;
	}
	put_u32((u32)x);
}

static void put_hex(u32 v, int digits)
{
	while (digits-- > 0)
		put_char("0123456789ABCDEF"[(v >> (4 * digits)) & 0xFU]);
}

static void send_line(void)
{
	u32 i, n = len;
	u8 sum = 0;

	for (i = 0; i < n; i++)
		sum ^= (u8)line[i];
	put_char('*');
	put_hex(sum, 2);
	put_char('\r');
	put_char('\n');
	for (i = 0; i < len; i++)
		outbyte(line[i]);
	len = 0;
}

static void send_status(u32 lost)
{
	u32 status = WORD(W_STATUS);

	put_char('S');
	put_char(',');
	put_hex(status & 0xFFU, 2);
	put_char(',');
	put_u32((status >> 8) & 1U);
	put_char(',');
	put_hex(WORD(W_CTRL), 8);
	put_char(',');
	put_u32(WORD(W_RESTARTS));
	put_char(',');
	put_u32(WORD(W_HEAD));
	put_char(',');
	put_u32(lost);
	send_line();
}

/* Returns 0 if the record was overwritten while it was being read. */
static int send_sample(u32 seq)
{
	u32 base = W_RING + REC_WORDS * (seq % RING_SIZE);
	u32 w[REC_WORDS];
	u32 i;

	/* Word 7 first and word 0 last: imu_reader writes them in the opposite
	   order, so a record that changes during the read cannot match twice. */
	for (i = REC_WORDS; i-- > 0U; )
		w[i] = WORD(base + i);
	if (w[0] != seq || w[7] != seq)
		return 0;

	put_char('D');
	put_char(',');
	put_u32(seq);
	put_char(',');
	put_u32(w[1]);
	put_char(',');
	put_s16((s16)(w[2] & 0xFFFFU));   /* ax */
	put_char(',');
	put_s16((s16)(w[2] >> 16));       /* ay */
	put_char(',');
	put_s16((s16)(w[3] & 0xFFFFU));   /* az */
	put_char(',');
	put_s16((s16)(w[3] >> 16));       /* gx */
	put_char(',');
	put_s16((s16)(w[4] & 0xFFFFU));   /* gy */
	put_char(',');
	put_s16((s16)(w[4] >> 16));       /* gz */
	put_char(',');
	put_s16((s16)(w[5] & 0xFFFFU));   /* temperature */
	send_line();
	return 1;
}

int main(void)
{
	u32 next, head, lost = 0;
	u32 idle_ms = 0, sent = 0;           /* since the last status line */

	xil_printf("\r\nIMU stream\r\n");
	if (WORD(W_MAGIC) != MAGIC) {
		/* the FPGA block writes this word once it has tried to reach the sensor */
		sleep(1);
		if (WORD(W_MAGIC) != MAGIC)
			xil_printf("ERROR: no imu_reader at 0x%08x. Is the right bitstream loaded?\r\n",
					BRAM_BASE);
	}

	next = WORD(W_HEAD);
	send_status(lost);

	while (1) {
		head = WORD(W_HEAD);
		if (head < next)                     /* FPGA was reset */
			next = head;
		if (head - next > RING_SIZE) {       /* fell more than one ring behind */
			lost += head - next - RING_SIZE;
			next = head - RING_SIZE;
		}

		if (next != head) {
			if (!send_sample(next))
				lost++;
			next++;
			sent++;
		} else {
			usleep(1000);
			idle_ms++;
		}

		/* idle_ms leaves out the time spent sending, so while samples arrive the
		   sample count sets the pace */
		if (sent >= STATUS_EVERY_SAMPLES || idle_ms >= STATUS_EVERY_MS) {
			send_status(lost);
			idle_ms = 0;
			sent = 0;
		}
	}
}
