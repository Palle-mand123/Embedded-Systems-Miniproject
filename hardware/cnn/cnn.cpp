/* CNN accelerator (top function cnn_top). Interface: ../nn.h.
 *
 *   160 x 6 -> conv 5 -> max 4 -> depthwise 5 -> pointwise -> max 4
 *           -> depthwise 3 -> pointwise -> average 2 -> fully connected -> 5 scores
 *
 * Integer arithmetic only, bit for bit the same as run_cnn in training/quantize.py.
 * The layers run one after the other. Inside a layer, one output value is computed per
 * clock cycle: the products of one output are parallel (30, 5, 16, 3, 24 and 5
 * multipliers), the outputs and time steps are sequential.
 */
#include "nn.h"
#include "nn_load.h"

typedef long long acc_t;        /* HLS trims this to the bits the sums need */

/* Rounds, applies ReLU and limits to 16 bits */
static short relu(acc_t acc, int frac) {
#pragma HLS INLINE
    frac &= 15;                 /* at most 12; keeps the shifter small */
    acc_t y = (acc + ((1 << frac) >> 1)) >> frac;
    return y < 0 ? 0 : y > 32767 ? 32767 : (short)y;
}

/* First convolution with max pooling. win holds the K1 time steps under the kernel;
 * step i brings in sample i and produces output i - K1/2. */
static void conv1_pool(short x[STEPS][CHANNELS], short w[C1][CHANNELS * K1], int b[C1], int frac,
                       short y[C1][STEPS / 4]) {
#pragma HLS INLINE off
    short win[CHANNELS][K1] = {{0}};
#pragma HLS ARRAY_PARTITION variable=win complete dim=0
    short best[C1];
#pragma HLS ARRAY_PARTITION variable=best complete
    for (int i = 0; i < STEPS + K1 / 2; i++)
        for (int o = 0; o < C1; o++) {
#pragma HLS PIPELINE II=1
            if (o == 0)
                for (int c = 0; c < CHANNELS; c++) {
                    for (int k = 0; k < K1 - 1; k++) win[c][k] = win[c][k + 1];
                    win[c][K1 - 1] = i < STEPS ? x[i][c] : (short)0;
                }
            acc_t acc = b[o];
            for (int c = 0; c < CHANNELS; c++)
                for (int k = 0; k < K1; k++) acc += w[o][c * K1 + k] * win[c][k];
            short v = relu(acc, frac);
            int t = i - K1 / 2;
            if (t >= 0) {
                short m = (t % 4 == 0 || v > best[o]) ? v : best[o];
                best[o] = m;
                if (t % 4 == 3) y[o][t / 4] = m;
            }
        }
}

template <int C, int N, int K>
static void depthwise(short x[C][N], short w[C][K], int b[C], int frac, short y[C][N]) {
#pragma HLS INLINE off
    short win[K];
#pragma HLS ARRAY_PARTITION variable=win complete
    for (int c = 0; c < C; c++)
        for (int i = 0; i < N + K / 2; i++) {
#pragma HLS PIPELINE II=1
            for (int k = 0; k < K - 1; k++) win[k] = i == 0 ? (short)0 : win[k + 1];
            win[K - 1] = i < N ? x[c][i] : (short)0;
            acc_t acc = b[c];
            for (int k = 0; k < K; k++) acc += w[c][k] * win[k];
            if (i >= K / 2) y[c][i - K / 2] = relu(acc, frac);
        }
}

/* Pointwise convolution with max pooling over POOL steps */
template <int IN, int OUT, int N, int POOL>
static void pointwise_pool(short x[IN][N], short w[OUT][IN], int b[OUT], int frac, short y[OUT][N / POOL]) {
#pragma HLS INLINE off
    short best[OUT];
#pragma HLS ARRAY_PARTITION variable=best complete
    for (int t = 0; t < N; t++)
        for (int o = 0; o < OUT; o++) {
#pragma HLS PIPELINE II=1
            acc_t acc = b[o];
            for (int c = 0; c < IN; c++) acc += w[o][c] * x[c][t];
            short v = relu(acc, frac);
            short m = (t % POOL == 0 || v > best[o]) ? v : best[o];
            best[o] = m;
            if (t % POOL == POOL - 1) y[o][t / POOL] = m;
        }
}

/* Average of two time steps, then the fully connected layer */
static void classifier(short x[C3][2 * BINS], short w[CLASSES][C3 * BINS], int b[CLASSES], int score[CLASSES]) {
#pragma HLS INLINE off
    acc_t acc[CLASSES];
#pragma HLS ARRAY_PARTITION variable=acc complete
    for (int k = 0; k < CLASSES; k++) {
#pragma HLS UNROLL
        acc[k] = b[k];
    }
    for (int o = 0; o < C3; o++)
        for (int t = 0; t < BINS; t++) {
#pragma HLS PIPELINE II=1
            short mean = (short)((x[o][2 * t] + x[o][2 * t + 1] + 1) >> 1);
            for (int k = 0; k < CLASSES; k++) acc[k] += w[k][o * BINS + t] * mean;
        }
    for (int k = 0; k < CLASSES; k++) {
#pragma HLS UNROLL
        score[k] = (int)acc[k];
    }
}

void cnn_top(const int *src_mem, int nn_cmd, int nn_result[RESULT_WORDS]) {
#pragma HLS INTERFACE m_axi port=src_mem offset=slave bundle=gmem depth=3200
#pragma HLS INTERFACE s_axilite port=src_mem bundle=control
#pragma HLS INTERFACE s_axilite port=nn_cmd bundle=control
#pragma HLS INTERFACE s_axilite port=nn_result bundle=control
#pragma HLS INTERFACE s_axilite port=return bundle=control

    /* Parameters and window stay here between calls */
    static short w1[C1][CHANNELS * K1], w2d[C1][K2], w2p[C2][C1], w3d[C2][K3], w3p[C3][C2], wf[CLASSES][C3 * BINS];
#pragma HLS ARRAY_PARTITION variable=w1 complete dim=2
#pragma HLS ARRAY_PARTITION variable=w2d complete dim=2
#pragma HLS ARRAY_PARTITION variable=w2p complete dim=2
#pragma HLS ARRAY_PARTITION variable=w3d complete dim=2
#pragma HLS ARRAY_PARTITION variable=w3p complete dim=2
#pragma HLS ARRAY_PARTITION variable=wf complete dim=1
    static int b1[C1], b2d[C1], b2p[C2], b3d[C2], b3p[C3], bf[CLASSES];
#pragma HLS ARRAY_PARTITION variable=bf complete
    static int f1, f2d, f2p, f3d, f3p;
    static bool have_params = false, have_window = false;
    static short x[STEPS][CHANNELS];
#pragma HLS ARRAY_PARTITION variable=x complete dim=2

    /* Between the layers */
    static short a1[C1][STEPS / 4], a2[C1][STEPS / 4], a3[C2][STEPS / 16], a4[C2][STEPS / 16], a5[C3][STEPS / 16];
#pragma HLS ARRAY_PARTITION variable=a2 complete dim=1
#pragma HLS ARRAY_PARTITION variable=a4 complete dim=1

    int status = ST_OK;
    int score[CLASSES] = {0};
#pragma HLS ARRAY_PARTITION variable=score complete

    if (nn_cmd == CMD_LOAD_PARAMS) {
        int pos = 0;
        unsigned sum = 0;
        have_params = false;
        int magic = load_word(src_mem, pos, sum);
        int words = load_word(src_mem, pos, sum);
        if (magic != CNN_MAGIC || words != CNN_WORDS) {
            status = ST_BAD_PARAMS;
        } else {
            f1 = load_word(src_mem, pos, sum);
            load_matrix<C1, CHANNELS * K1>(src_mem, pos, sum, w1);
            load_vector<C1>(src_mem, pos, sum, b1);
            f2d = load_word(src_mem, pos, sum);
            load_matrix<C1, K2>(src_mem, pos, sum, w2d);
            load_vector<C1>(src_mem, pos, sum, b2d);
            f2p = load_word(src_mem, pos, sum);
            load_matrix<C2, C1>(src_mem, pos, sum, w2p);
            load_vector<C2>(src_mem, pos, sum, b2p);
            f3d = load_word(src_mem, pos, sum);
            load_matrix<C2, K3>(src_mem, pos, sum, w3d);
            load_vector<C2>(src_mem, pos, sum, b3d);
            f3p = load_word(src_mem, pos, sum);
            load_matrix<C3, C2>(src_mem, pos, sum, w3p);
            load_vector<C3>(src_mem, pos, sum, b3p);
            load_word(src_mem, pos, sum);               /* the scores keep their fraction */
            load_matrix<CLASSES, C3 * BINS>(src_mem, pos, sum, wf);
            load_vector<CLASSES>(src_mem, pos, sum, bf);
            if ((unsigned)src_mem[pos] == sum) have_params = true;
            else status = ST_BAD_PARAMS;
        }
    } else if (nn_cmd == CMD_LOAD_WINDOW) {
        load_window(src_mem, x);
        have_window = true;
    } else if (nn_cmd != CMD_RUN) {
        status = ST_BAD_CMD;
    } else if (!have_params) {
        status = ST_NO_PARAMS;
    } else if (!have_window) {
        status = ST_NO_WINDOW;
    } else {
        conv1_pool(x, w1, b1, f1, a1);
        depthwise<C1, STEPS / 4, K2>(a1, w2d, b2d, f2d, a2);
        pointwise_pool<C1, C2, STEPS / 4, 4>(a2, w2p, b2p, f2p, a3);
        depthwise<C2, STEPS / 16, K3>(a3, w3d, b3d, f3d, a4);
        pointwise_pool<C2, C3, STEPS / 16, 1>(a4, w3p, b3p, f3p, a5);
        classifier(a5, wf, bf, score);
    }

    for (int i = 0; i < RESULT_WORDS; i++) {
#pragma HLS PIPELINE II=1
        nn_result[i] = i == 0 ? status : i <= CLASSES ? score[i - 1] : 0;
    }
}
