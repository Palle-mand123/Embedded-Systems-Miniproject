/* Shared by the CNN and SNN accelerators, their testbench and the board program.
 *
 * Both accelerators have exactly the same ports:
 *
 *   src_mem    address in DDR to read from (AXI master)
 *   nn_cmd     CMD_LOAD_PARAMS  copy a parameter block into the accelerator
 *              CMD_LOAD_WINDOW  copy one normalized window into the accelerator
 *              CMD_RUN          classify the stored window (src_mem is not used)
 *   nn_result  [0] status, [1..5] class scores, [6..8] spikes: input, hidden 1, hidden 2
 *              (the CNN always reports 0 spikes)
 *
 * The weights are loaded at run time, so new weights, or weights for another filter,
 * need no new synthesis and no new bitstream.
 *
 * Parameter block, one value per 32-bit word (made by training/pack_params.py):
 *   magic, number of words, parameters, sum of all words before it
 * Window: STEPS x CHANNELS int16, two per word, the first one in the low half.
 *
 * Plain C types only, so the same source also runs on the ARM and on a PC.
 */
#ifndef NN_H
#define NN_H

#define STEPS        160
#define CHANNELS     6
#define CLASSES      5
#define WINDOW_WORDS (STEPS * CHANNELS / 2)

/* CNN: channels after each convolution, kernel lengths, time bins before the last layer */
#define C1   16
#define C2   24
#define C3   32
#define K1   5
#define K2   5
#define K3   3
#define BINS (STEPS / 32)

/* SNN: neurons in the two hidden layers */
#define H1   64
#define H2   32
#define BETA_FRAC 10

/* Number of words in each parameter block */
#define CNN_WORDS (3 + (1 + C1 * CHANNELS * K1 + C1) + (1 + C1 * K2 + C1) + (1 + C2 * C1 + C2) \
                     + (1 + C2 * K3 + C2) + (1 + C3 * C2 + C3) + (1 + CLASSES * C3 * BINS + CLASSES))
#define SNN_WORDS (3 + 1 + (1 + H1 * 2 * CHANNELS + 2 * H1) + (1 + H2 * H1 + 2 * H2) + (1 + CLASSES * H2 + 2 * CLASSES))
#define MEM_WORDS 3200          /* at least as large as both blocks; also depth= in both sources */

#define CNN_MAGIC 0x434E4E31    /* "CNN1" */
#define SNN_MAGIC 0x534E4E31    /* "SNN1" */

#define CMD_LOAD_PARAMS 0
#define CMD_LOAD_WINDOW 1
#define CMD_RUN         2

#define ST_OK         0
#define ST_BAD_PARAMS 1         /* wrong magic, length or checksum: load again */
#define ST_NO_PARAMS  2         /* CMD_RUN before a correct parameter block */
#define ST_NO_WINDOW  3         /* CMD_RUN before a window */
#define ST_BAD_CMD    4

#define RESULT_WORDS  9

void cnn_top(const int *src_mem, int nn_cmd, int nn_result[RESULT_WORDS]);
void snn_top(const int *src_mem, int nn_cmd, int nn_result[RESULT_WORDS]);

#endif
