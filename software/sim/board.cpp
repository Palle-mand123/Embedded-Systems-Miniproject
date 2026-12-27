/* Simulated board: runs software/board/gesture/main.cpp on a PC.
 *
 *   software/sim/run_sim.sh [--speed 20] [--faults none,lost,gap,stop,restart] recording.csv ...
 *
 * It prints the name of a serial port that live.py and replay.py can open. The HLS source
 * of the accelerators runs in place of the hardware. A recording from data/raw starts to
 * play at GO, the next one at the next GO. --faults damages the 1st, 2nd, ... gesture.
 * --speed makes the clock run faster. Times reported in the simulation mean nothing.
 */
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <string>
#include <termios.h>
#include <time.h>
#include <unistd.h>
#include <vector>

#include "nn.h"
#include "xil_types.h"

struct Sample { u32 dt; short v[6]; short temp; };
typedef std::vector<Sample> Recording;

static std::vector<Recording> recordings;
static std::vector<std::string> faults;
static double speed = 1;
static int port;
static int gestures = 0;            /* number of GO signals so far */
static u32 leds = 0;

static u32 bram[2048], ip_reg[2][64], ip_done[2];
static u32 head = 0, t_us = 0, play_from = 0;
static double next_us = 0;

static double clock_us(void)
{
    timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    static const double start = t.tv_sec * 1e6 + t.tv_nsec / 1e3;
    return (t.tv_sec * 1e6 + t.tv_nsec / 1e3 - start) * speed;
}

static void real_sleep(double us)
{
    timespec t = {(time_t)(us / 1e6), (long)((long long)(us * 1e3) % 1000000000LL)};
    nanosleep(&t, 0);
}

/* imu_reader.vhd: writes all samples that are due */
static void imu(void)
{
    while (clock_us() >= next_us) {
        Sample s = {10080, {0, 0, 4098, 0, 0, 0}, 0};
        std::string fault = gestures > 0 && gestures <= (int)faults.size() ? faults[gestures - 1] : "none";
        u32 i = head - play_from;
        if (gestures > 0 && !recordings.empty()) {
            const Recording &r = recordings[(gestures - 1) % recordings.size()];
            if (i < r.size()) s = r[i];
        }
        if (i == 100 && fault == "stop") {
            if (clock_us() < next_us + 500000) return;      /* silent for half a second */
            next_us = clock_us();
            fault = "none";
        }
        if (i == 100 && fault == "gap") s.dt = 40000;
        if (i == 100 && fault == "restart") bram[4]++;
        for (int n = i == 100 && fault == "lost" ? 200 : 1; n > 0; n--) {
            u32 *w = &bram[1024 + 8 * (head % 128)];
            t_us += s.dt;
            w[0] = w[7] = head;
            w[1] = t_us;
            for (int k = 0; k < 3; k++) w[2 + k] = (u32)(u16)s.v[2 * k] | (u32)(u16)s.v[2 * k + 1] << 16;
            w[5] = (u16)s.temp;
            head++;
        }
        bram[0] = 0x494D5532;
        bram[1] = head;
        bram[2] = 0x16C;
        next_us += s.dt;
    }
}

u32 Xil_In32(UINTPTR a)
{
    if (a >= 0x40000000U && a < 0x40002000U) {
        imu();
        if (a == 0x40000004U) {
            real_sleep(20);     /* the program polls this word; be kind to the PC */
        }
        return bram[(a - 0x40000000U) / 4];
    }
    for (int m = 0; m < 2; m++) {
        UINTPTR base = m == 0 ? 0x43C00000U : 0x43C10000U;
        if (a >= base && a < base + 256) {
            if (a != base) return ip_reg[m][(a - base) / 4];
            u32 done = ip_done[m];
            ip_done[m] = 0;         /* ap_done clears when it is read */
            return 4U | done << 1;
        }
    }
    if (a == 0x41200000U) {         /* the main loop reads the buttons all the time */
        real_sleep(200);
        return 0;
    }
    if (a == 0xF8F00200U) return (u32)(u64)(clock_us() * 325);
    if (a == 0xF8F00204U) return (u32)((u64)(clock_us() * 325) >> 32);
    if (a == 0xE000002CU) {
        fd_set f;
        timeval none = {0, 0};
        FD_ZERO(&f);
        FD_SET(port, &f);
        return 0x08U | (select(port + 1, &f, 0, 0, &none) > 0 ? 0U : 0x02U);
    }
    if (a == 0xE0000030U) {
        u8 c = 0;
        if (read(port, &c, 1) != 1) exit(0);
        return c;
    }
    if (a == 0xF8F00208U) return 0;
    fprintf(stderr, "read from unknown address 0x%lx\n", (unsigned long)a);
    exit(1);
}

void Xil_Out32(UINTPTR a, u32 v)
{
    for (int m = 0; m < 2; m++) {
        UINTPTR base = m == 0 ? 0x43C00000U : 0x43C10000U;
        if (a < base || a >= base + 256) continue;
        ip_reg[m][(a - base) / 4] = v;
        if (a == base && (v & 1U)) {
            (m == 0 ? cnn_top : snn_top)((const int *)(UINTPTR)ip_reg[m][4], (int)ip_reg[m][7], (int *)&ip_reg[m][16]);
            ip_done[m] = 1;
        }
        return;
    }
    if (a == 0xE0000030U) {
        u8 c = (u8)v;
        while (write(port, &c, 1) != 1) real_sleep(100);
    } else if (a == 0x41200008U) {
        if (v == 3U && leds != 3U) {        /* GO */
            imu();
            gestures++;
            play_from = head;
        }
        leds = v;
    }
}

void usleep_scaled(unsigned long us) { real_sleep(us / speed); }

static Recording load(const char *path)
{
    Recording r;
    char line[256];
    u32 before = 0;
    FILE *f = fopen(path, "r");
    if (!f) { perror(path); exit(1); }
    while (fgets(line, sizeof line, f)) {
        unsigned seq, t;
        int v[7];
        if (sscanf(line, "%u,%u,%d,%d,%d,%d,%d,%d,%d", &seq, &t, v, v + 1, v + 2, v + 3, v + 4, v + 5, v + 6) != 9) continue;
        Sample s = {r.empty() ? 10080 : t - before, {0}, (short)v[6]};
        for (int i = 0; i < 6; i++) s.v[i] = (short)v[i];
        before = t;
        r.push_back(s);
    }
    fclose(f);
    return r;
}

int board_main(void);

int main(int argc, char **argv)
{
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--speed") && i + 1 < argc) speed = atof(argv[++i]);
        else if (!strcmp(argv[i], "--faults") && i + 1 < argc) {
            for (char *p = strtok(argv[++i], ","); p; p = strtok(0, ",")) faults.push_back(p);
        } else recordings.push_back(load(argv[i]));
    }
    port = posix_openpt(O_RDWR | O_NOCTTY);
    if (port < 0 || grantpt(port) || unlockpt(port)) { perror("pty"); return 1; }
    int keep_open = open(ptsname(port), O_RDWR | O_NOCTTY);
    termios t;
    tcgetattr(keep_open, &t);
    cfmakeraw(&t);
    tcsetattr(keep_open, TCSANOW, &t);
    printf("%s\n", ptsname(port));
    fflush(stdout);
    return board_main();
}
