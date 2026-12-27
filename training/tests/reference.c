/* Both networks in plain C, checked against the vectors from export_c.py.
 * Same integer arithmetic as training/quantize.py; the starting point for HLS.
 *   gcc -O2 -DSNN -I training/weights/snn_fir training/tests/reference.c && ./a.out
 */
#include <stdio.h>
#include "weights.h"
#include "vectors.h"

typedef long long wide;

#ifdef SNN
#define H1 (int)(sizeof(FC1_B) / sizeof(int))
#define H2 (int)(sizeof(FC2_B) / sizeof(int))

static int hidden[2];

/* One LIF neuron: returns the spike and updates mem */
static int lif(int *mem, int current, int beta, int frac) {
    int u = (int)(((wide)*mem * beta) >> BETA_FRAC) + current;
    int spike = u >= (1 << frac);
    *mem = u - (spike << frac);
    return spike;
}

static void network(const short x[STEPS][CHANNELS], int score[CLASSES]) {
    int ref[CHANNELS], m1[H1] = {0}, m2[H2] = {0}, m3[CLASSES] = {0};
    hidden[0] = hidden[1] = 0;
    for (int c = 0; c < CHANNELS; c++) ref[c] = x[0][c];
    for (int k = 0; k < CLASSES; k++) score[k] = 0;
    for (int t = 0; t < STEPS; t++) {
        int in[2 * CHANNELS], s1[H1], s2[H2];
        for (int c = 0; c < CHANNELS; c++) {
            in[c] = x[t][c] - ref[c] >= SPIKE_THRESHOLD;
            in[c + CHANNELS] = ref[c] - x[t][c] >= SPIKE_THRESHOLD;
            ref[c] += SPIKE_THRESHOLD * (in[c] - in[c + CHANNELS]);
        }
        for (int j = 0; j < H1; j++) {
            int sum = FC1_B[j];
            for (int i = 0; i < 2 * CHANNELS; i++) if (in[i]) sum += FC1_W[j][i];
            hidden[0] += s1[j] = lif(&m1[j], sum, FC1_BETA[j], FC1_FRAC);
        }
        for (int j = 0; j < H2; j++) {
            int sum = FC2_B[j];
            for (int i = 0; i < H1; i++) if (s1[i]) sum += FC2_W[j][i];
            hidden[1] += s2[j] = lif(&m2[j], sum, FC2_BETA[j], FC2_FRAC);
        }
        for (int k = 0; k < CLASSES; k++) {
            int sum = FC3_B[k];
            for (int i = 0; i < H2; i++) if (s2[i]) sum += FC3_W[k][i];
            m3[k] = (int)(((wide)m3[k] * FC3_BETA[k]) >> BETA_FRAC) + sum;
            score[k] += m3[k];
        }
    }
}
#else
#define C1 (int)(sizeof(CONV1_B) / sizeof(int))
#define C2 (int)(sizeof(PW2_B) / sizeof(int))
#define C3 (int)(sizeof(PW3_B) / sizeof(int))
#define BINS (STEPS / 32)

static int relu(wide acc, int frac) {
    wide y = (acc + ((1 << frac) >> 1)) >> frac;
    return y < 0 ? 0 : y > 32767 ? 32767 : (int)y;
}

/* Depthwise convolution of length k, then pointwise */
#define SEPARABLE(name, IN, OUT, K, N, DW, PW)                                       \
    static void name(int x[IN][N], int y[OUT][N]) {                                  \
        static int d[IN][N];                                                         \
        for (int c = 0; c < IN; c++)                                                 \
            for (int t = 0; t < N; t++) {                                            \
                wide acc = DW##_B[c];                                                \
                for (int i = 0; i < K; i++) {                                        \
                    int p = t + i - K / 2;                                           \
                    if (p >= 0 && p < N) acc += (wide)DW##_W[c][i] * x[c][p];        \
                }                                                                    \
                d[c][t] = relu(acc, DW##_FRAC);                                      \
            }                                                                        \
        for (int o = 0; o < OUT; o++)                                                \
            for (int t = 0; t < N; t++) {                                            \
                wide acc = PW##_B[o];                                                \
                for (int c = 0; c < IN; c++) acc += (wide)PW##_W[o][c] * d[c][t];    \
                y[o][t] = relu(acc, PW##_FRAC);                                      \
            }                                                                        \
    }
SEPARABLE(block2, C1, C2, 5, STEPS / 4, DW2, PW2)
SEPARABLE(block3, C2, C3, 3, STEPS / 16, DW3, PW3)

static int max4(const int *p) {
    int m = p[0];
    for (int i = 1; i < 4; i++) if (p[i] > m) m = p[i];
    return m;
}

static void network(const short x[STEPS][CHANNELS], int score[CLASSES]) {
    static int a[C1][STEPS], a4[C1][STEPS / 4], b[C2][STEPS / 4], b4[C2][STEPS / 16], c[C3][STEPS / 16];
    for (int o = 0; o < C1; o++)
        for (int t = 0; t < STEPS; t++) {
            wide acc = CONV1_B[o];
            for (int ch = 0; ch < CHANNELS; ch++)
                for (int i = 0; i < 5; i++) {
                    int p = t + i - 2;
                    if (p >= 0 && p < STEPS) acc += (wide)CONV1_W[o][ch][i] * x[p][ch];
                }
            a[o][t] = relu(acc, CONV1_FRAC);
        }
    for (int o = 0; o < C1; o++) for (int t = 0; t < STEPS / 4; t++) a4[o][t] = max4(&a[o][4 * t]);
    block2(a4, b);
    for (int o = 0; o < C2; o++) for (int t = 0; t < STEPS / 16; t++) b4[o][t] = max4(&b[o][4 * t]);
    block3(b4, c);
    for (int k = 0; k < CLASSES; k++) {
        wide acc = FC_B[k];
        for (int o = 0; o < C3; o++)
            for (int t = 0; t < BINS; t++)
                acc += (wide)FC_W[k][o * BINS + t] * ((c[o][2 * t] + c[o][2 * t + 1] + 1) >> 1);
        score[k] = (int)acc;
    }
}
#endif

int main(void) {
    int wrong = 0;
    for (int v = 0; v < VECTORS; v++) {
        int score[CLASSES], bad = 0;
        network(VECTOR_X[v], score);
        for (int k = 0; k < CLASSES; k++) bad |= score[k] != VECTOR_SCORE[v][k];
#ifdef SNN
        bad |= hidden[0] != VECTOR_HIDDEN_SPIKES[v][0] || hidden[1] != VECTOR_HIDDEN_SPIKES[v][1];
#endif
        wrong += bad;
    }
    printf("%s: %d of %d vectors give exactly the expected scores\n", wrong ? "FAIL" : "PASS", VECTORS - wrong, VECTORS);
    return wrong != 0;
}
