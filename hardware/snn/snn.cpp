/* SNN accelerator (top function snn_top). Interface: ../nn.h.
 *
 *   160 x 6 -> spike encoder, 12 lines -> 64 LIF -> 32 LIF -> 5 leaky integrators -> 5 scores
 *
 * One simulation step per window sample. For every neuron and step:
 *   u = ((beta * mem) >> 10) + bias + the weights of the inputs that spiked
 *   spike = u >= 2^frac,  mem = u - spike * 2^frac
 * The output neurons do not spike; a score is the sum of the membrane over all steps.
 *
 * Integer arithmetic only, bit for bit the same as encode in training/preprocessing and
 * run_snn in training/quantize.py. One neuron is computed per clock cycle. Its weights are
 * only added, never multiplied, because a spike is 0 or 1; the only multiplication is the
 * leak. Every neuron is updated in every step, so the time does not depend on the spikes.
 */
#include "nn.h"
#include "nn_load.h"

/* Signed threshold (send-on-delta) encoder: lines 0..5 rising, 6..11 falling */
static int encode(short x[STEPS][CHANNELS], int t, int threshold, int ref[CHANNELS], bool spike[2 * CHANNELS]) {
#pragma HLS INLINE off
#pragma HLS PIPELINE II=1
    int count = 0;
    for (int c = 0; c < CHANNELS; c++) {
        int now = x[t][c], old = t == 0 ? now : ref[c];
        bool on = now - old >= threshold, off = old - now >= threshold;
        ref[c] = on ? old + threshold : off ? old - threshold : old;
        spike[c] = on;
        spike[c + CHANNELS] = off;
        count += on + off;
    }
    return count;
}

static int leak(int mem, short beta) {
#pragma HLS INLINE
    return (int)(((long long)mem * beta) >> BETA_FRAC);
}

/* One time step of a layer of LIF neurons. Returns the number of spikes. */
template <int IN, int OUT>
static int lif_layer(bool in[IN], short w[OUT][IN], int b[OUT], short beta[OUT], int frac, bool first,
                     int mem[OUT], bool out[OUT]) {
#pragma HLS INLINE off
    int count = 0;
    const int one = 1 << (frac & 15);           /* threshold 1.0; frac is at most 12 */
    for (int j = 0; j < OUT; j++) {
#pragma HLS PIPELINE II=1
        int current = b[j];
        for (int i = 0; i < IN; i++) current += in[i] ? w[j][i] : (short)0;
        int u = (first ? 0 : leak(mem[j], beta[j])) + current;
        bool spike = u >= one;
        mem[j] = spike ? u - one : u;
        out[j] = spike;
        count += spike;
    }
    return count;
}

/* One time step of the output layer: no spikes, the membranes are added up */
static void readout(bool in[H2], short w[CLASSES][H2], int b[CLASSES], short beta[CLASSES], bool first,
                    int mem[CLASSES], int score[CLASSES]) {
#pragma HLS INLINE off
    for (int k = 0; k < CLASSES; k++) {
#pragma HLS PIPELINE II=1
        int current = b[k];
        for (int i = 0; i < H2; i++) current += in[i] ? w[k][i] : (short)0;
        int u = (first ? 0 : leak(mem[k], beta[k])) + current;
        mem[k] = u;
        score[k] = (first ? 0 : score[k]) + u;
    }
}

void snn_top(const int *src_mem, int nn_cmd, int nn_result[RESULT_WORDS]) {
#pragma HLS INTERFACE m_axi port=src_mem offset=slave bundle=gmem depth=3200
#pragma HLS INTERFACE s_axilite port=src_mem bundle=control
#pragma HLS INTERFACE s_axilite port=nn_cmd bundle=control
#pragma HLS INTERFACE s_axilite port=nn_result bundle=control
#pragma HLS INTERFACE s_axilite port=return bundle=control

    /* Parameters and window stay here between calls */
    static short w1[H1][2 * CHANNELS], w2[H2][H1], w3[CLASSES][H2];
#pragma HLS ARRAY_PARTITION variable=w1 complete dim=2
#pragma HLS ARRAY_PARTITION variable=w2 complete dim=2
#pragma HLS ARRAY_PARTITION variable=w3 complete dim=2
    static int b1[H1], b2[H2], b3[CLASSES];
    static short beta1[H1], beta2[H2], beta3[CLASSES];
    static int f1, f2, threshold;
    static bool have_params = false, have_window = false;
    static short x[STEPS][CHANNELS];
#pragma HLS ARRAY_PARTITION variable=x complete dim=2

    /* Neuron state. It is ignored in the first step, so every window starts from zero. */
    static int mem1[H1], mem2[H2];
    int mem3[CLASSES], ref[CHANNELS];
#pragma HLS ARRAY_PARTITION variable=mem3 complete
#pragma HLS ARRAY_PARTITION variable=ref complete
    bool s0[2 * CHANNELS], s1[H1], s2[H2];
#pragma HLS ARRAY_PARTITION variable=s0 complete
#pragma HLS ARRAY_PARTITION variable=s1 complete
#pragma HLS ARRAY_PARTITION variable=s2 complete

    int status = ST_OK;
    int score[CLASSES] = {0}, spikes[3] = {0};
#pragma HLS ARRAY_PARTITION variable=score complete
#pragma HLS ARRAY_PARTITION variable=spikes complete

    if (nn_cmd == CMD_LOAD_PARAMS) {
        int pos = 0;
        unsigned sum = 0;
        have_params = false;
        int magic = load_word(src_mem, pos, sum);
        int words = load_word(src_mem, pos, sum);
        if (magic != SNN_MAGIC || words != SNN_WORDS) {
            status = ST_BAD_PARAMS;
        } else {
            threshold = load_word(src_mem, pos, sum);
            f1 = load_word(src_mem, pos, sum);
            load_matrix<H1, 2 * CHANNELS>(src_mem, pos, sum, w1);
            load_vector<H1>(src_mem, pos, sum, b1);
            load_vector<H1>(src_mem, pos, sum, beta1);
            f2 = load_word(src_mem, pos, sum);
            load_matrix<H2, H1>(src_mem, pos, sum, w2);
            load_vector<H2>(src_mem, pos, sum, b2);
            load_vector<H2>(src_mem, pos, sum, beta2);
            load_word(src_mem, pos, sum);               /* the scores keep their fraction */
            load_matrix<CLASSES, H2>(src_mem, pos, sum, w3);
            load_vector<CLASSES>(src_mem, pos, sum, b3);
            load_vector<CLASSES>(src_mem, pos, sum, beta3);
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
        for (int t = 0; t < STEPS; t++) {
            spikes[0] += encode(x, t, threshold, ref, s0);
            spikes[1] += lif_layer<2 * CHANNELS, H1>(s0, w1, b1, beta1, f1, t == 0, mem1, s1);
            spikes[2] += lif_layer<H1, H2>(s1, w2, b2, beta2, f2, t == 0, mem2, s2);
            readout(s2, w3, b3, beta3, t == 0, mem3, score);
        }
    }

    for (int i = 0; i < RESULT_WORDS; i++) {
#pragma HLS PIPELINE II=1
        nn_result[i] = i == 0 ? status : i <= CLASSES ? score[i - 1] : spikes[i - 1 - CLASSES];
    }
}
