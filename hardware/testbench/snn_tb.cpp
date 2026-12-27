#define MODEL "SNN"
#define TOP snn_top
#define WORDS SNN_WORDS
#define PARAMS_OF(filter) PARAMS_SNN_##filter
#define EXPECT_OF(filter) EXPECT_SNN_##filter
#include "nn_tb.h"
