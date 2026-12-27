/*
 * Live gesture recognition on the PYNQ-Z2 with both accelerators.
 *
 *   IMU -> imu_reader (PL) -> BRAM -> [ filter -> normalize -> window ] (this program)
 *       -> DDR -> CNN and SNN accelerator (PL) -> [ highest score -> UART ]
 *
 * Commands, one character each, 115200 baud:
 *   g  recognize one gesture (or press BTN0)     r f i  use raw, FIR or IIR data (BTN1: next)
 *   s  self test                                 b      time every step, 100 times
 *   t  send the samples of the last gesture      v      version and settings
 *   p  classify a recording sent by the PC, see replay()
 *
 * Every line ends with "*XX", the XOR of all characters before the '*'. First field:
 *   V,<parameter checksum>,<timer Hz>,<optimized 0/1>,<note>   version
 *   F,<filter>                        active filter
 *   C,<3 2 1 GO STOP>                 countdown
 *   R,<id>,<seq>,<t_us>,<start>,<model>,<filter>,<gesture>,<5 scores>,<3 spike counts>,
 *     <prepare ns>,<transfer ns>,<inference ns>,<response ns>
 *       seq, t_us: last sample in the window. response: from that sample to the result.
 *   L,<id>,<filter>,<first seq>,<last seq>,<lost>,<window us>,<filter ns mean>,<filter ns max>,<UART ns for both results>
 *   T,<seq>,<t_us>,<6 raw>,<6 FIR>,<6 IIR>
 *   H,<id>,<hash FIR>,<hash IIR>      hash of the filtered recording, to compare with the PC
 *   S,<model>,<filter>,<right on FPGA>,<right on ARM>,<windows>
 *   B,<step>,<model>,<filter>,<runs>,<mean ns>,<min>,<max>,<standard deviation>
 *   E,<text>                          error
 *   Z,<command>                       command finished
 */
#include "sleep.h"
#include "xil_cache.h"
#include "xil_io.h"
#include "xil_types.h"
#include "xparameters.h"
#include "xcnn_top_hw.h"
#include "xsnn_top_hw.h"

#include "nn.h"
#include "filters.h"
#include "network_params.h"

/* ---- addresses, set in hardware/vivado/build_gesture.tcl ------------------------------ */
#define BRAM_BASE   0x40000000U
#define GPIO_BASE   0x41200000U
#define CNN_BASE    0x43C00000U
#define SNN_BASE    0x43C10000U
#define UART_BASE   0xE0000000U         /* PS UART0, already set to 115200 baud at start */
#define TIMER_BASE  0xF8F00200U         /* Cortex-A9 global timer, half the CPU clock */
#define TIMER_HZ    (XPAR_CPU_CORE_CLOCK_FREQ_HZ / 2U)

/* ---- imu_reader.vhd: layout of the BRAM ------------------------------------------------ */
#define WORD(i)     Xil_In32(BRAM_BASE + 4U * (u32)(i))
#define MAGIC       0x494D5532U
#define W_MAGIC     0
#define W_HEAD      1
#define W_STATUS    2
#define W_RESTARTS  4
#define W_RING      1024
#define RING_SIZE   128U
#define REC_WORDS   8U

/* ---- window, as in training/configs/config.json ---------------------------------------- */
#define DECIMATE    2
#define WINDOW      (STEPS * DECIMATE)
#define MAX_START   40
#define START_STEP  10
#define LIVE_START  20                  /* 0.2 s after GO, the middle of the trained range */
#define LIVE_LENGTH (LIVE_START + WINDOW)
#define REPLAY_LENGTH (MAX_START + WINDOW)
#define LATE_US     15000U              /* samples are 10 ms apart */

#define BENCH_RUNS  100

enum { CNN, SNN, MODELS };
static const char *const MODEL_NAME[MODELS] = {"CNN", "SNN"};
static const char *const FILTER_NAME[FILTERS] = {"raw", "fir", "iir"};
static const char *const GESTURE[CLASSES] = {"circle", "square", "triangle", "line", "idle"};

static const int *const PARAMS[MODELS][FILTERS] = {{PARAMS_CNN_RAW, PARAMS_CNN_FIR, PARAMS_CNN_IIR},
                                                   {PARAMS_SNN_RAW, PARAMS_SNN_FIR, PARAMS_SNN_IIR}};
static const int WORDS[MODELS] = {CNN_WORDS, SNN_WORDS};
static const int *const NORM_MEAN[FILTERS] = {NORM_MEAN_RAW, NORM_MEAN_FIR, NORM_MEAN_IIR};
static const int *const NORM_GAIN[FILTERS] = {NORM_GAIN_RAW, NORM_GAIN_FIR, NORM_GAIN_IIR};
static const short (*const TEST_X[FILTERS])[STEPS][CHANNELS] = {TEST_X_RAW, TEST_X_FIR, TEST_X_IIR};
static const int (*const EXPECT[MODELS][FILTERS])[CLASSES + 3] = {{EXPECT_CNN_RAW, EXPECT_CNN_FIR, EXPECT_CNN_IIR},
                                                                {EXPECT_SNN_RAW, EXPECT_SNN_FIR, EXPECT_SNN_IIR}};

typedef struct {
    u32 base, src, cmd, result;
    bool wide;                          /* 64-bit address register */
    void (*software)(const int *, int, int *);
} ip_t;
static const ip_t IP[MODELS] = {
    {CNN_BASE, XCNN_TOP_CONTROL_ADDR_SRC_MEM_DATA, XCNN_TOP_CONTROL_ADDR_NN_CMD_DATA,
     XCNN_TOP_CONTROL_ADDR_NN_RESULT_BASE, XCNN_TOP_CONTROL_BITS_SRC_MEM_DATA > 32, cnn_top},
    {SNN_BASE, XSNN_TOP_CONTROL_ADDR_SRC_MEM_DATA, XSNN_TOP_CONTROL_ADDR_NN_CMD_DATA,
     XSNN_TOP_CONTROL_ADDR_NN_RESULT_BASE, XSNN_TOP_CONTROL_BITS_SRC_MEM_DATA > 32, snn_top},
};

typedef struct { u32 seq, t_us; short v[AXES]; } sample_t;

/* The stack is only 8 KB, so everything large is static */
static sample_t capture[REPLAY_LENGTH];
static int captured = 0;
static short filtered[FILTERS][REPLAY_LENGTH][AXES];
static int window_mem[WINDOW_WORDS] __attribute__((aligned(64)));
static int loaded[MODELS] = {-1, -1};   /* which filter's weights each accelerator holds */
static int active = FIR;
static u32 live_id = 0;

/* ---- time ------------------------------------------------------------------------------ */
static u64 now(void)
{
    u32 high, low;
    do {
        high = Xil_In32(TIMER_BASE + 4U);
        low = Xil_In32(TIMER_BASE);
    } while (high != Xil_In32(TIMER_BASE + 4U));
    return (u64)high << 32 | low;
}

static u32 ns_since(u64 start)
{
    return (u32)((now() - start) * 1000000000ULL / TIMER_HZ);
}

/* ---- UART ------------------------------------------------------------------------------ */
#define UART_SR       (UART_BASE + 0x2CU)
#define UART_FIFO     (UART_BASE + 0x30U)
#define SR_RX_EMPTY   0x02U
#define SR_TX_EMPTY   0x08U
#define SR_TX_FULL    0x10U
#define SR_TX_ACTIVE  0x800U

static u8 line_sum;

static void put_raw(char c)
{
    while (Xil_In32(UART_SR) & SR_TX_FULL) { }
    Xil_Out32(UART_FIFO, (u32)(u8)c);
}

static void put(char c) { line_sum ^= (u8)c; put_raw(c); }
static void put(const char *s) { while (*s) put(*s++); }

static void put(u32 v)
{
    char digits[10];
    int n = 0;
    do digits[n++] = (char)('0' + v % 10U); while ((v /= 10U) != 0U);
    while (n > 0) put(digits[--n]);
}

static void put(int v)
{
    if (v < 0) put('-');
    put(v < 0 ? 0U - (u32)v : (u32)v);
}

static void put_hex(u32 v, int digits)
{
    while (digits-- > 0) put("0123456789ABCDEF"[(v >> (4 * digits)) & 0xFU]);
}

static void begin(char kind) { line_sum = 0; put(kind); }
template <typename T> static void field(T v) { put(','); put(v); }

static void end(void)
{
    u8 sum = line_sum;
    put('*');
    put_hex(sum, 2);
    put_raw('\r');
    put_raw('\n');
}

static void flush(void) { while ((Xil_In32(UART_SR) & (SR_TX_EMPTY | SR_TX_ACTIVE)) != SR_TX_EMPTY) { } }
static void message(char kind, const char *text) { begin(kind); field(text); end(); }

static bool key(char *c)
{
    if (Xil_In32(UART_SR) & SR_RX_EMPTY) return false;
    *c = (char)Xil_In32(UART_FIFO);
    return true;
}

/* 16-bit value, low byte first. False if the PC stops sending for 0.2 s. */
static bool get16(u16 *v)
{
    char c;
    *v = 0;
    for (int i = 0; i < 2; i++) {
        u64 start = now();
        while (!key(&c))
            if (now() - start > TIMER_HZ / 5U) return false;
        *v |= (u16)((u8)c << (8 * i));
    }
    return true;
}

/* ---- accelerators ---------------------------------------------------------------------- */

/* One command on one accelerator. Returns its status, or -1 if it does not answer. */
static int run_ip(int model, int cmd, const int *src, int *result, u32 *ns)
{
    const ip_t *ip = &IP[model];
    u64 start = now();

    Xil_Out32(ip->base + ip->src, (u32)(UINTPTR)src);
    if (ip->wide) Xil_Out32(ip->base + ip->src + 4U, 0U);
    Xil_Out32(ip->base + ip->cmd, (u32)cmd);
    Xil_Out32(ip->base, 1U);                                    /* ap_start */
    while ((Xil_In32(ip->base) & 2U) == 0U)                     /* ap_done */
        if (now() - start > TIMER_HZ / 20U) return -1;
    if (result != 0)
        for (int i = 0; i < CLASSES + 3; i++) result[i] = (int)Xil_In32(ip->base + ip->result + 4U + 4U * (u32)i);
    int status = (int)Xil_In32(ip->base + ip->result);
    if (ns != 0) *ns = ns_since(start);
    return status;
}

static bool ip_ok(int model, int status)
{
    if (status == ST_OK) return true;
    begin('E');
    field(MODEL_NAME[model]);
    put(status < 0 ? " accelerator does not answer" : " accelerator reports status ");
    if (status >= 0) put(status);
    end();
    loaded[model] = -1;
    return false;
}

static bool load_params(int model, int filter, u32 *ns)
{
    const int *p = PARAMS[model][filter];
    Xil_DCacheFlushRange((INTPTR)p, (u32)WORDS[model] * 4U);
    if (!ip_ok(model, run_ip(model, CMD_LOAD_PARAMS, p, 0, ns))) return false;
    loaded[model] = filter;
    return true;
}

static int best(const int *score)
{
    int k = 0;
    for (int i = 1; i < CLASSES; i++) if (score[i] > score[k]) k = i;
    return k;
}

/* ---- window ---------------------------------------------------------------------------- */

static void pack_window(const short *v)
{
    for (int i = 0; i < WINDOW_WORDS; i++)
        window_mem[i] = (int)((u32)(u16)v[2 * i] | (u32)(u16)v[2 * i + 1] << 16);
}

/* Every second sample from x[0] on, normalized with the numbers from training */
static void prepare_window(const short (*x)[AXES], int filter)
{
    static short w[STEPS][CHANNELS];
    const int *mean = NORM_MEAN[filter], *gain = NORM_GAIN[filter];
    for (int t = 0; t < STEPS; t++)
        for (int c = 0; c < CHANNELS; c++) {
            long long v = ((long long)(x[DECIMATE * t][c] - mean[c]) * gain[c] + 32768) >> 16;
            w[t][c] = (short)(v > 2047 ? 2047 : v < -2047 ? -2047 : v);
        }
    pack_window(&w[0][0]);
}

typedef struct { u32 id; const sample_t *last; int start, filter; u32 prepare_ns; u64 sampled; } job_t;
typedef struct { int r[CLASSES + 3]; u32 transfer_ns, run_ns, response_ns; } answer_t;

/* Transfers the prepared window to one accelerator and runs it */
static bool classify(int model, const job_t *job, answer_t *a)
{
    if (loaded[model] != job->filter && !load_params(model, job->filter, 0)) return false;
    u64 start = now();
    Xil_DCacheFlushRange((INTPTR)window_mem, sizeof window_mem);
    if (!ip_ok(model, run_ip(model, CMD_LOAD_WINDOW, window_mem, 0, 0))) return false;
    a->transfer_ns = ns_since(start);
    if (!ip_ok(model, run_ip(model, CMD_RUN, window_mem, a->r, &a->run_ns))) return false;
    a->response_ns = job->sampled != 0U ? ns_since(job->sampled) : 0U;
    return true;
}

static void send_result(int model, const job_t *job, const answer_t *a)
{
    begin('R');
    field(job->id);
    field(job->last->seq);
    field(job->last->t_us);
    field(job->start);
    field(MODEL_NAME[model]);
    field(FILTER_NAME[job->filter]);
    field(GESTURE[best(a->r)]);
    for (int i = 0; i < CLASSES + 3; i++) field(a->r[i]);
    field(job->prepare_ns);
    field(a->transfer_ns);
    field(a->run_ns);
    field(a->response_ns);
    end();
}

/* Both networks on the same window, one after the other. The results are sent afterwards,
 * so the slow UART does not count in the response time. */
static bool classify_both(const job_t *job, u32 *uart_ns)
{
    answer_t a[MODELS];
    for (int m = 0; m < MODELS; m++) if (!classify(m, job, &a[m])) return false;
    flush();
    u64 start = now();
    for (int m = 0; m < MODELS; m++) send_result(m, job, &a[m]);
    flush();
    *uart_ns = ns_since(start);
    return true;
}

/* ---- live ------------------------------------------------------------------------------ */

static void leds(u32 on) { Xil_Out32(GPIO_BASE + 8U, on); }

/* Reads record seq. False if it was overwritten: imu_reader writes word 0 first and
 * word 7 last, so reading the other way round finds a change during the read. */
static bool read_sample(u32 seq, sample_t *s)
{
    u32 at = W_RING + REC_WORDS * (seq % RING_SIZE), w[REC_WORDS];
    for (u32 i = REC_WORDS; i-- > 0U; ) w[i] = WORD(at + i);
    s->seq = seq;
    s->t_us = w[1];
    for (int i = 0; i < AXES; i++) s->v[i] = (short)(w[2 + i / 2] >> (16 * (i % 2)));
    return w[0] == seq && w[7] == seq;
}

static void gesture(void)
{
    filter_t f;
    u32 filter_max = 0, lost = 0;
    u64 filter_sum = 0;
    job_t job;

    if (((WORD(W_STATUS) >> 8) & 1U) == 0U) {
        message('E', "the IMU does not answer");
        return;
    }
    live_id++;
    for (int n = 3; n > 0; n--) {
        begin('C'); field(n); end();
        leds(1U);
        usleep(300000);
        leds(0U);
        usleep(300000);
    }
    message('C', "GO");
    leds(3U);

    /* From here on every sample counts. The BRAM keeps the last 1.3 s. */
    captured = 0;
    filter_reset(&f, active);
    u32 restarts = WORD(W_RESTARTS), first = WORD(W_HEAD);
    u64 seen = now();
    const char *problem = 0;
    while (captured < LIVE_LENGTH && problem == 0) {
        u32 next = first + (u32)captured, head = WORD(W_HEAD);
        sample_t *s = &capture[captured];
        if (WORD(W_RESTARTS) != restarts || head < next) {
            problem = "the IMU was restarted during the gesture";
        } else if (head == next) {
            if (now() - seen > TIMER_HZ / 10U) problem = "no samples from the IMU";
        } else if (head - next > RING_SIZE || !read_sample(next, s)) {
            lost++;
            problem = "samples were lost";
        } else {
            seen = now();
            if (captured > 0 && s->t_us - s[-1].t_us > LATE_US) problem = "gap in the samples";
            filter_step(&f, s->v, filtered[active][captured]);
            u32 ns = ns_since(seen);
            filter_sum += ns;
            if (ns > filter_max) filter_max = ns;
            captured++;
        }
    }
    leds(0U);
    if (problem != 0) {
        captured = 0;
        message('E', problem);
        return;
    }

    job.id = live_id;
    job.last = &capture[LIVE_START + DECIMATE * (STEPS - 1)];
    job.start = LIVE_START;
    job.filter = active;
    job.sampled = seen;
    u64 start = now();
    prepare_window(&filtered[active][LIVE_START], active);
    job.prepare_ns = ns_since(start);
    u32 uart_ns;
    if (!classify_both(&job, &uart_ns)) return;
    message('C', "STOP");
    begin('L');
    field(live_id);
    field(FILTER_NAME[active]);
    field(first);
    field(capture[captured - 1].seq);
    field(lost);
    field(capture[captured - 1].t_us - capture[0].t_us);
    field((u32)(filter_sum / (u32)captured));
    field(filter_max);
    field(uart_ns);
    end();
}

/* Runs the last recording through one filter */
static void filter_all(int kind, int count)
{
    filter_t f;
    filter_reset(&f, kind);
    for (int i = 0; i < count; i++) filter_step(&f, capture[i].v, filtered[kind][i]);
}

static void trace(void)
{
    if (captured == 0) {
        message('E', "no gesture recorded yet");
        return;
    }
    for (int k = 0; k < FILTERS; k++) filter_all(k, captured);
    for (int i = 0; i < captured; i++) {
        begin('T');
        field(capture[i].seq);
        field(capture[i].t_us);
        for (int k = 0; k < FILTERS; k++)
            for (int c = 0; c < AXES; c++) field((int)filtered[k][i][c]);
        end();
    }
}

/* ---- replay ---------------------------------------------------------------------------- */

static u32 hash(u32 h, u16 v) { return (h ^ v) * 16777619U; }       /* FNV-1a on 16-bit values */

/* After 'p' the PC sends 16-bit values, low byte first:
 *   id, REPLAY_LENGTH x 6 raw counts, hash of all these values (low half, high half)
 * The recording goes through all three filters, five windows and both networks. */
static void replay(void)
{
    u16 id, v, low, high;
    u32 h = 2166136261U;

    captured = 0;                       /* the PC's samples replace the last gesture */
    if (!get16(&id)) {
        message('E', "recording is incomplete");
        return;
    }
    h = hash(h, id);
    for (int i = 0; i < REPLAY_LENGTH; i++) {
        capture[i].seq = (u32)i;
        capture[i].t_us = 0;
        for (int c = 0; c < AXES; c++) {
            if (!get16(&v)) {
                message('E', "recording is incomplete");
                return;
            }
            capture[i].v[c] = (short)v;
            h = hash(h, v);
        }
    }
    if (!get16(&low) || !get16(&high)) {
        message('E', "recording is incomplete");
        return;
    }
    if (h != ((u32)high << 16 | low)) {
        message('E', "recording is damaged");
        return;
    }

    for (int k = 0; k < FILTERS; k++) filter_all(k, REPLAY_LENGTH);
    begin('H');
    field((u32)id);
    for (int k = FIR; k < FILTERS; k++) {
        h = 2166136261U;
        for (int i = 0; i < REPLAY_LENGTH; i++)
            for (int c = 0; c < AXES; c++) h = hash(h, (u16)filtered[k][i][c]);
        field(h);
    }
    end();
    for (int k = 0; k < FILTERS; k++)
        for (int s = 0; s <= MAX_START; s += START_STEP) {
            job_t job;
            u32 uart_ns;
            u64 start = now();
            prepare_window(&filtered[k][s], k);
            job.prepare_ns = ns_since(start);
            job.id = id;
            job.last = &capture[s + DECIMATE * (STEPS - 1)];
            job.start = s;
            job.filter = k;
            job.sampled = 0;
            if (!classify_both(&job, &uart_ns)) return;
        }
}

/* ---- self test and timing -------------------------------------------------------------- */

static bool same(const int *a, const int *b)
{
    for (int i = 0; i < CLASSES + 3; i++) if (a[i] != b[i]) return false;
    return true;
}

/* Known windows through both accelerators, and through the same code on the ARM */
static void self_test(void)
{
    int r[RESULT_WORDS];
    bool all = true;
    for (int k = 0; k < FILTERS; k++)
        for (int m = 0; m < MODELS; m++) {
            int fpga = 0, arm = 0;
            if (load_params(m, k, 0))
                for (int v = 0; v < TEST_WINDOWS; v++) {
                    pack_window(&TEST_X[k][v][0][0]);
                    Xil_DCacheFlushRange((INTPTR)window_mem, sizeof window_mem);
                    fpga += run_ip(m, CMD_LOAD_WINDOW, window_mem, 0, 0) == ST_OK
                         && run_ip(m, CMD_RUN, window_mem, r, 0) == ST_OK && same(r, EXPECT[m][k][v]);
                }
            IP[m].software(PARAMS[m][k], CMD_LOAD_PARAMS, r);
            for (int v = 0; v < TEST_WINDOWS; v++) {
                pack_window(&TEST_X[k][v][0][0]);
                IP[m].software(window_mem, CMD_LOAD_WINDOW, r);
                IP[m].software(window_mem, CMD_RUN, r);
                arm += r[0] == ST_OK && same(r + 1, EXPECT[m][k][v]);
            }
            all = all && fpga == TEST_WINDOWS && arm == TEST_WINDOWS;
            begin('S');
            field(MODEL_NAME[m]);
            field(FILTER_NAME[k]);
            field(fpga);
            field(arm);
            field(TEST_WINDOWS);
            end();
        }
    message('S', all ? "PASSED" : "FAILED");
}

static u32 runs[BENCH_RUNS];

static void report(const char *step, const char *model, int filter)
{
    u64 sum = 0, squares = 0;
    u32 low = runs[0], high = runs[0], root = 0;
    for (int i = 0; i < BENCH_RUNS; i++) {
        sum += runs[i];
        if (runs[i] < low) low = runs[i];
        if (runs[i] > high) high = runs[i];
    }
    u32 mean = (u32)(sum / BENCH_RUNS);
    for (int i = 0; i < BENCH_RUNS; i++) {
        long long d = (long long)runs[i] - mean;
        squares += (u64)(d * d);
    }
    squares /= BENCH_RUNS - 1;
    for (u32 bit = 1U << 31; bit != 0U; bit >>= 1)      /* integer square root */
        if ((u64)(root | bit) * (root | bit) <= squares) root |= bit;
    begin('B');
    field(step);
    field(model);
    field(FILTER_NAME[filter]);
    field(BENCH_RUNS);
    field(mean);
    field(low);
    field(high);
    field(root);
    end();
}

/* The time does not depend on the data, so any samples will do */
static void bench(void)
{
    int r[RESULT_WORDS];
    u64 start;
    for (int k = 0; k < FILTERS; k++) {
        filter_t f;
        filter_reset(&f, k);
        for (int i = 0; i < BENCH_RUNS; i++) {
            start = now();
            filter_step(&f, capture[i].v, filtered[k][i]);
            runs[i] = ns_since(start);
        }
        report("filter one sample", "ARM", k);
        filter_all(k, REPLAY_LENGTH);
        for (int i = 0; i < BENCH_RUNS; i++) {
            start = now();
            prepare_window(filtered[k], k);
            runs[i] = ns_since(start);
        }
        report("prepare window", "ARM", k);

        pack_window(&TEST_X[k][0][0][0]);
        for (int m = 0; m < MODELS; m++) {
            for (int i = 0; i < BENCH_RUNS; i++) if (!load_params(m, k, &runs[i])) return;
            report("load weights", MODEL_NAME[m], k);
            for (int i = 0; i < BENCH_RUNS; i++) {
                start = now();
                Xil_DCacheFlushRange((INTPTR)window_mem, sizeof window_mem);
                if (!ip_ok(m, run_ip(m, CMD_LOAD_WINDOW, window_mem, 0, 0))) return;
                runs[i] = ns_since(start);
            }
            report("transfer window", MODEL_NAME[m], k);
            for (int i = 0; i < BENCH_RUNS; i++)
                if (!ip_ok(m, run_ip(m, CMD_RUN, window_mem, r, &runs[i]))) return;
            report("inference", MODEL_NAME[m], k);
            IP[m].software(PARAMS[m][k], CMD_LOAD_PARAMS, r);
            IP[m].software(window_mem, CMD_LOAD_WINDOW, r);
            for (int i = 0; i < BENCH_RUNS; i++) {
                start = now();
                IP[m].software(window_mem, CMD_RUN, r);
                runs[i] = ns_since(start);
            }
            report("inference on ARM", MODEL_NAME[m], k);
        }
    }
}

/* ---- main ------------------------------------------------------------------------------ */

static void version(void)
{
    u32 sum = 0;
    for (int m = 0; m < MODELS; m++)
        for (int k = 0; k < FILTERS; k++) sum = sum * 31U + (u32)PARAMS[m][k][WORDS[m] - 1];
    begin('V');
    field(sum);
    field((u32)TIMER_HZ);
#ifdef __OPTIMIZE__
    field(1);
#else
    field(0);
#endif
    field(PARAMS_NOTE);
    end();
    message('F', FILTER_NAME[active]);
}

static void command(char c)
{
    switch (c) {
    case 'g': gesture(); break;
    case 'r': active = RAW; message('F', FILTER_NAME[active]); break;
    case 'f': active = FIR; message('F', FILTER_NAME[active]); break;
    case 'i': active = IIR; message('F', FILTER_NAME[active]); break;
    case 's': self_test(); break;
    case 'b': bench(); break;
    case 't': trace(); break;
    case 'p': replay(); break;
    case 'v': version(); break;
    default: return;                    /* line endings and unknown characters */
    }
    begin('Z');
    put(',');
    put(c);
    end();
}

int main(void)
{
    u32 buttons = 0;
    char c;

    Xil_ICacheEnable();
    Xil_DCacheEnable();
    Xil_Out32(TIMER_BASE + 8U, Xil_In32(TIMER_BASE + 8U) | 1U);     /* start the global timer */
    Xil_Out32(GPIO_BASE + 4U, 0xFU);                                /* buttons are inputs */
    Xil_Out32(GPIO_BASE + 12U, 0U);                                 /* LEDs are outputs */
    leds(0U);

    put_raw('\r');
    put_raw('\n');
    sleep(1);                                                       /* imu_reader starts up */
    if (WORD(W_MAGIC) != MAGIC) message('E', "no imu_reader: is the right bitstream loaded?");
    version();
    self_test();
    for (int m = 0; m < MODELS; m++) load_params(m, active, 0);
    message('Z', "ready");

    while (1) {
        if (key(&c)) command(c);
        u32 pressed = Xil_In32(GPIO_BASE) & 3U;
        if (pressed != buttons) {
            usleep(20000);                                          /* contact bounce */
            pressed = Xil_In32(GPIO_BASE) & 3U;
            u32 edge = pressed & ~buttons;
            buttons = pressed;
            if (edge & 1U) command('g');
            else if (edge & 2U) command(active == RAW ? 'f' : active == FIR ? 'i' : 'r');
        }
    }
}
