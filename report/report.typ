// Exam report. Build with: python3 report/build.py
// Everything inside #missing[...] is not known yet and is printed in yellow.
#let has(name) = sys.inputs.at(name, default: "") != ""
#let load(name) = if has(name) { json(sys.inputs.at(name)) } else { none }
#let test = load("test")
#let sweep = load("sweep")
#let board = load("timing")

#let missing(body) = highlight(fill: rgb("#ffe45c"), body)
#let pct(x, digits: 1) = str(calc.round(x * 100, digits: digits)) + " %"
#let models = ("cnn", "snn")
#let filters = ("raw", "fir", "iir")
#let labels = ("circle", "square", "triangle", "line", "idle")
#let filter-name = (raw: "raw", fir: "FIR", iir: "IIR")
#let row(m, f) = test.find(r => r.model == m and r.filter == f)
// Number with a fixed count of decimals, and with thousands separators
#let fixed(x, digits) = {
  let parts = str(calc.round(x * 1.0, digits: digits)).split(".")
  let whole = parts.at(0).rev().clusters().chunks(3).map(c => c.join()).join(",").rev()
  if digits == 0 { whole } else { whole + "." + parts.at(1, default: "") + "0" * (digits - parts.at(1, default: "").len()) }
}
#let us(step, where, f, key: "mean_ns") = {
  board.find(r => r.step == step and r.at("where") == where and r.filter == f).at(key) / 1000
}
#let time(step, where, f, digits: 1) = fixed(us(step, where, f), digits)
#let time-sd(step, where, f, digits: 2) = [#fixed(us(step, where, f), digits) ± #fixed(us(step, where, f, key: "sd_ns"), digits)]
// Prepare, transfer and inference together
#let total(m, f) = us("prepare window", "ARM", f) + us("transfer window", m, f) + us("inference", m, f)

#set document(title: "FPGA-Accelerated Hand-Gesture Recognition", author: "Patrick Ørsted Povey Andersen")
#set page(paper: "a4", margin: (x: 1.5cm, top: 1.3cm, bottom: 1.4cm), columns: 2,
  footer: context align(center, text(8pt)[#counter(page).display("1/1", both: true)]))
#set columns(gutter: 0.6cm)
#set text(font: "Libertinus Serif", size: 9.4pt, lang: "en", region: "GB")
#set par(justify: true, leading: 0.5em, spacing: 0.62em)
#set heading(numbering: "1.1")
#show heading.where(level: 1): it => block(above: 0.85em, below: 0.45em, text(10.5pt, it))
#show heading.where(level: 2): it => block(above: 0.7em, below: 0.4em, text(9.3pt, it))
#show raw.where(block: true): set block(breakable: false)
#show raw: set text(font: "DejaVu Sans Mono", size: 7pt)
#set figure(gap: 0.45em)
#show figure: set block(above: 0.7em, below: 0.8em)
#show figure.caption: set text(7.8pt)
#show figure.caption: set par(leading: 0.42em, justify: false)
#show figure.where(kind: table): set figure.caption(position: top)
#set table(stroke: none, inset: (x: 3pt, y: 2.1pt))
#show table: set text(7.8pt)
#show table: set par(justify: false)
#set list(indent: 0.2em, body-indent: 0.4em, spacing: 0.5em)
#let rule = table.hline(stroke: 0.5pt)

#place(top + center, scope: "parent", float: true, clearance: 0.8em)[
  #text(15pt, weight: "bold")[Mini Project: FPGA-Accelerated Hand-Gesture Recognition] \
  #v(-0.3em)
  #text(10pt)[Comparing a CNN and an SNN on IMU data from the PYNQ-Z2] \
  #v(-0.2em)
  #text(8.5pt)[Patrick Ørsted Povey Andersen · Board: PYNQ-Z2 (xc7z020clg400-1) · Tools: Vivado, Vitis and Vitis HLS 2026.1 \
    Code and data: #link("https://github.com/Palle-mand123/Embedded-Systems-Miniproject") · Video: #missing[YouTube link] \
    AI has been used for planning, code, analysis and the report text, see the last section]
]

= Overview
The system recognises gestures that are drawn by moving an IMU: a circle, a square, a triangle, a straight line, or no gesture (idle). The FPGA reads the IMU, the ARM processor filters the samples, and two accelerators in the FPGA classify the gesture: a convolutional neural network (CNN) and a spiking neural network (SNN). Both answers are sent to a PC over UART (@system). I compare the two networks on raw, FIR-filtered and IIR-filtered data, which gives six configurations.

On the board, one CNN inference takes #time("inference", "CNN", "fir") µs and one SNN inference #time("inference", "SNN", "fir") µs. On a test session that was not used for training or any choice, the CNN is right in #pct(row("cnn", "fir").accuracy) and the SNN in #pct(row("snn", "fir").accuracy) of the FIR-filtered windows. This difference is too small to say that one is more accurate, so I prefer the CNN for its speed.

#place(top, scope: "parent", float: true, clearance: 0.8em, [#figure(
  image("figures/system.pdf", width: 100%),
  caption: [Block diagram with the PL/PS boundary, interfaces and data formats. The numbers are the timing points in @timing: (1) filter one sample, (2) prepare the window, (3) transfer it, (4) inference, (5) send the results. In live use one of the three paths raw, FIR and IIR is active.],
) <system>])

= Gestures and dataset
*Sensor.* The LSM6DSO32 measures acceleration (±8 g) and rotation rate (±1000 dps) on three axes each, and all six channels are used. It is set to 104 Hz. The timestamps from the FPGA show that the real rate is 99.2 Hz, so the filters are designed for 99.2 Hz.

*Difference from the brief.* The brief describes an IMU mounted on the hand. My IMU is plugged directly into the PMOD B connector and I had no wires to extend it, so I taped the PYNQ-Z2 to a larger wooden board and made the gestures by moving *the whole board* with both hands (@gestures). This is heavier than a sensor, so the movements are probably slower and smoother than with a sensor on the hand.

#figure(
  grid(columns: (3.6cm, 1fr), gutter: 5pt, align: horizon,
    image("figures/setup.jpg", width: 100%),
    image("figures/gestures.pdf", width: 100%)),
  caption: [Left: the PYNQ-Z2 taped to the wooden board, with the IMU at its right edge. Right: the five classes. The red dot is the start.],
) <gestures>

*Gestures.* The board is held flat, with the buttons of the PYNQ-Z2 towards me. Circle, square and triangle are drawn clockwise and upright, as if on a wall, so they move mainly along the sensor's y and z axes. The line goes from left to right along the table, on the y axis (@gestures). A script gives the signal GO, I draw the gesture once and hold still until it says stop. Each recording is 416 samples (4.2 s), in raw counts with sequence number and timestamp. The script refuses recordings with missing samples and asks for the gestures in random order.

#figure(
  table(columns: 5, align: (left, left, center, center, left),
    rule, [*Session*], [*Recorded*], [*Per class*], [*Total*], [*Used for*], rule,
    [s1], [27/12, 19:27 to 19:45], [20], [100], [80 train., 20 valid.],
    [s2], [28/12, 14:05 to 14:21], [20], [100], [80 train., 20 valid.],
    [s3], [28/12, 15:12 to 15:29], [20], [100], [test only], rule),
  caption: [Recordings. All five classes have the same number, and one person made all of them.],
) <data>

*Split.* Whole recordings are assigned to training, validation or test before any windows are cut, so windows from one recording are never in two parts. The whole session s3 is kept for testing (@data). s2 and s3 were recorded on the same afternoon with a break of 50 minutes, so the test shows how well the networks handle a new session by the same person, not a new user.

*Differences between sessions.* In s1 the board was moving in my hands in all 20 idle recordings. In s2, 10 of the 20 were lying still on the table, and in s3 11 of the 20. The lines were also drawn faster in s2: the median peak along y was 0.78 g, against 0.30 g in s1.

*Window.* A window is 320 samples (3.2 s), which holds the whole gesture. It can start 0, 0.1, 0.2, 0.3 or 0.4 s after GO, so each recording gives five overlapping windows. The starts are the same for all classes, so no window is chosen by looking at the signal. After filtering, every second sample is kept, which gives 160 × 6 values. Each channel is normalised with the mean and standard deviation of the training windows.

= FIR and IIR filters
*Specification.* Both filters are low-pass filters with the same specification: at most 0.5 dB change up to 8 Hz and at least 40 dB attenuation from 20 Hz. In the 160 gestures from s1 and s2, 95 % of the signal power is below 6.6 Hz in all channels, except ax (12 Hz) and, for the line, az (13 Hz). Those two are not drawing directions. The stopband must start below 24.8 Hz, because keeping every second sample would otherwise fold higher frequencies into the signal. The raw path has no such protection.

#figure(placement: auto,
  table(columns: (auto, 1fr, 1fr), align: left + top,
    rule, [], [*FIR*], [*IIR*], rule,
    [Type], [equiripple, 19 taps], [Butterworth, order 6, three second-order sections],
    [Coefficient format], [Q1.15, 16 bits], [Q2.14, 16 bits],
    [Accumulator needed], [32 bits], [40 bits],
    [State, six channels], [19 samples each, 228 bytes], [12 values of 32 bits each, 288 bytes],
    [Multiplications], [19 per sample and channel], [15 per sample and channel],
    [Coefficients, integers], [143, 65, −305, −908, −1210, −455, 1757, 4955, 7841, *9002*, then mirrored], [b: 922, 1845, 922 / 1018, 2037, 1018 / 1243, 2485, 1243 \ a: −17531, 4836 / −19359, 7048 / −23627, 12214],
    [Group delay, 0 to 8 Hz], [90.7 ms, constant], [63 to 105 ms],
    [Noise above 20 Hz, acc.], [−27 to −29 dB], [−27 to −29 dB],
    [Noise above 20 Hz, gyro], [−13 to −14 dB], [−14 to −15 dB],
    [Distortion, 0 to 8 Hz], [0.9 to 2.2 %], [3.5 to 7.9 %],
    [Time on the ARM], [#time("filter one sample", "ARM", "fir", digits: 2) µs per sample], [#time("filter one sample", "ARM", "iir", digits: 2) µs per sample],
    [FPGA resources], [none, runs on the ARM], [none, runs on the ARM], rule),
  caption: [The two filters. Noise is measured on 40 idle recordings and distortion on 160 gestures.],
) <filter-table>

*What was measured.* There is no noise-free signal to compare with. Noise is therefore the power above 20 Hz while idle, before and after the filter. Distortion is the change of the signal below 8 Hz after the best constant delay is removed. The FIR changes the shape less because its delay is the same for all frequencies (@filters). In floating point the noise would fall by 50 dB or more. The output is rounded to whole sensor counts, and this rounding is what limits the result to the values in @filter-table.

*State.* The state is kept from sample to sample within a recording and reset between recordings. It starts as if the first sample had always been there. Gravity is a constant 1 g, and starting from zero would turn it into a large step. With this start, a constant input comes out unchanged from the first sample.

*Stability.* After rounding the coefficients, the poles of the three IIR sections have radius 0.54, 0.66 and 0.86. All are below 1, so the filter is stable.

*Choice for live use.* I chose the FIR before looking at the test session. The validation data does not separate the filters: both networks get all FIR windows right, and only the SNN with IIR makes mistakes (98.5 %). The FIR delays all frequencies equally and changes the movement less. It costs up to 30 ms more delay than the IIR and 1.2 µs more ARM time per sample, and neither matters here.

#place(top, scope: "parent", float: true, clearance: 0.8em, [#figure(
  image("figures/filters.pdf", width: 100%),
  caption: [Fixed-point filters. (a) Gain, with the passband in grey and the 40 dB limit dashed. (b) Delay in the passband. (c, d) One circle from the training data before and after filtering.],
) <filters>])

= The two networks
Both networks get the same 160 × 6 window and give five scores. The class with the highest score is the answer. They are trained in PyTorch with the same recordings, loss (cross-entropy), optimiser (AdamW, learning rate up to 0.003 in a one-cycle schedule, weight decay 0.001), batch size (64) and 60 epochs. To reduce overfitting, every training window gets a random start, a tilt of up to 10°, and ±10 % in size and speed. The epoch and one of three random seeds are chosen by the lowest validation loss. The test session is not used for any choice.

== CNN
The CNN slides small filters along the time axis (@cnn). After the first layer it uses depthwise separable convolutions, as in Lecture 7: first one filter per channel, then a 1 × 1 convolution that mixes the channels. This needs far fewer weights and multipliers than normal convolutions, so all products for one output value can be calculated in the same clock cycle. The last layer sees five time steps separately instead of one average, because the order of the strokes is what separates the shapes.

#figure(
  table(columns: 4, align: (left, center, right, right),
    rule, [*Layer*], [*Output (time × ch.)*], [*Weights*], [*Mult.*], rule,
    [Conv 5, max-pool 4], [40 × 16], [480], [76,800],
    [Depthwise 5], [40 × 16], [80], [3,200],
    [Pointwise, max-pool 4], [10 × 24], [384], [15,360],
    [Depthwise 3], [10 × 24], [72], [720],
    [Pointwise, average 2], [5 × 32], [768], [7,680],
    [Fully connected], [5 scores], [800], [800], rule,
    [*Total*], [], [*2,584*], [*104,560*], rule),
  caption: [CNN. Each convolution is followed by batch normalisation and ReLU. With biases and batch normalisation there are 2,813 trained parameters. Dropout 0.2 before the last layer.],
) <cnn>

== SNN
*Spike encoding.* Each channel remembers a reference value that starts at the first sample. When the signal is one threshold above it, an ON spike is sent and the reference moves up by one threshold. When it is one threshold below, an OFF spike is sent and the reference moves down. Six channels therefore give 12 spike lines, and positive and negative changes have separate lines. The encoder only uses the present and past samples, so it works live.

*Neurons.* The 12 lines go to 64 neurons, then 32, then 5 outputs, all fully connected. They are leaky integrate-and-fire neurons, as in Lecture 8. In each of the 160 time steps:
$ u = beta dot m + sum_i w_i s_i + b, quad s = (u >= 1), quad m = u - s $
Here $m$ is the membrane potential, $s_i$ are the input spikes and $beta$ is the leak. A neuron that spikes has 1 subtracted from its potential. Each neuron learns its own $beta$, so some remember only the latest movement and others most of the gesture. The outputs do not spike, and their mean potential over all steps is the score. The network has 3,178 parameters.

*Training.* The SNN is trained directly, not converted from the CNN as in my Assignment 2. A spike has no useful derivative, so the backward pass uses the smooth function $1 \/ (1 + 10 |u - 1|)^2$ instead (surrogate gradient). A small penalty on the number of hidden spikes is added to the loss.

*Trade-off.* A lower encoding threshold gives more spikes and more detail. I trained the SNN with six thresholds and use the largest one whose validation accuracy is within one point of the best (@sweep). A threshold of 0.8 gives about eight times fewer input spikes than 0.05, but costs 5 to 9 points of accuracy. The chosen thresholds differ, so the spike counts of the three filters cannot be compared directly.

#let thresholds = (0.05, 0.1, 0.2, 0.3, 0.5, 0.8)
#figure(
  table(columns: 7, align: (left, ..(center,) * 6),
    rule, [*Threshold (std. dev.)*], ..thresholds.map(t => [*#t*]), rule,
    ..filters.map(f => ([Accuracy, #filter-name.at(f)], ..thresholds.map(t => if sweep == none { missing[–] } else {
      pct(sweep.find(r => r.filter == f and r.threshold == t).val_accuracy, digits: 0) }))).flatten(),
    ..filters.map(f => ([Input spikes, #filter-name.at(f)], ..thresholds.map(t => if sweep == none { missing[–] } else {
      str(calc.round(sweep.find(r => r.filter == f and r.threshold == t).input_spikes)) }))).flatten(), rule),
  caption: [SNN on validation data, one seed: accuracy and input spikes per window for each encoding threshold. Chosen: 0.2 for raw, 0.1 for FIR and 0.3 for IIR.],
) <sweep>

== Integer versions
The FPGA uses integers only. Weights are 16-bit with up to 12 fractional bits per layer, and biases and scores are 32-bit. In the network input, 256 means one standard deviation. Batch normalisation is folded into the CNN weights. The stored parameters take 5,636 bytes for the CNN and 6,558 bytes for the SNN. #if test == none [#missing[Float and integer versions give the same class in – % of the test windows.]] else [The float and integer versions give the same class in at least #pct(calc.min(..test.map(r => r.float_integer_agreement))) of the test windows.]

= Hardware and software
== Partition
@system shows the system. The FPGA part (PL) reads the sensor and runs the two networks. The ARM (PS) filters, normalises, builds the window, starts the accelerators and sends the result. I placed the filters on the ARM because one FIR step for all six channels takes #time("filter one sample", "ARM", "fir", digits: 1) µs, and a new sample arrives only every 10.1 ms. That is 0.02 % of the time, so filters in the FPGA would use resources without making the system faster.

*Acquisition.* `imu_reader` is a state machine in VHDL. It checks the sensor's identity (WHO_AM_I), writes the settings and reads them back. Then it asks for new data every 250 µs and reads all six channels in one SPI transfer, so they belong to the same moment. Each sample is stored once, with sequence number and time in µs, in a ring of 128 samples in BRAM. The ARM can therefore be 1.3 s late before a sample is overwritten.

*Control.* @flow shows the program on the ARM. If a sample is missing or late, or the sensor restarts, the gesture gives an error and no result. Lost data is therefore never hidden.

#figure(
  image("figures/flow.pdf", width: 96%),
  caption: [Control flow of the program on the ARM.],
) <flow>

== Accelerators
Both accelerators are written in C++ for Vitis HLS and have the same ports. The ARM gives a command and reads the scores over AXI-Lite. The accelerator reads weights and window from DDR as AXI master. The ARM flushes its data cache first, so that the accelerator does not read old data. There are three commands: load weights, load window and run. The weights are loaded at run time and protected by a checksum, so *one bitstream holds all six configurations*, and new weights need no new hardware.

*CNN.* The layers run one after the other. Each clock cycle gives one output value, with all its products (up to 30) calculated in parallel. This is why the CNN uses many DSP blocks.

*SNN.* All layers run for each of the 160 time steps. One neuron is updated per clock cycle:
```cpp
for (int j = 0; j < OUT; j++) {
#pragma HLS PIPELINE II=1
  int current = b[j];
  for (int i = 0; i < IN; i++)  // all in parallel
    current += in[i] ? w[j][i] : (short)0;
  int u = (first ? 0 : leak(mem[j], beta[j])) + current;
  bool spike = u >= one;
  mem[j] = spike ? u - one : u;
  out[j] = spike;
}
```
A spike is 0 or 1, so the weights are only added. The only multiplication is the leak, and the SNN therefore needs almost no DSP blocks. The membranes are kept in the accelerator during a window, and `first` clears them for the next one. The spike encoder is also in the accelerator, so its time is included in the SNN inference time.

== UART output
The link runs at 115200 baud. Each result line holds the gesture number, sequence number and time of the last sample, model, filter, predicted gesture, five scores, spike counts and measured times, and ends with a checksum. @live shows a live run.

#figure(
  rect(width: 100%, height: 4.2cm, fill: rgb("#ffe45c"), stroke: none, align(center + horizon, text(7.5pt)[Screenshot of live.py on the PC: one gesture with the answer of both networks])),
  caption: [Live recognition on the board, as shown on the PC.],
) <live>

= Verification
Every step is compared with the step before it (@verification). The Python integer version is the reference, and the hardware must give *exactly* the same scores, not only the same class.

#place(bottom, scope: "parent", float: true, clearance: 0.8em, [#figure(
  table(columns: (auto, 1fr, 1fr), align: left + top,
    rule, [*What*], [*How*], [*Result*], rule,
    [`imu_reader`], [VHDL testbench with a sensor model, including wrong identity and broken connection. Then on the board.], [Every sample stored exactly once, no false samples. On the board: 99.2 Hz and no missing samples.],
    [Filters], [Fixed point against floating point on 5 extreme signals and 200 recordings.], [At most 0.52 counts difference, no overflow, IIR stable.],
    [Accelerators, HLS C simulation], [10 windows per configuration against Python. Damaged weights, wrong order and unknown commands.], [All scores and spike counts identical. All errors refused.],
    [Whole program, simulated on a PC], [Recordings with lost samples, a gap, no data and a sensor restart.], [An error and no result in each case. Complete gestures give the reference scores.],
    [Accelerators on the board], [The same 60 windows on the FPGA and on the ARM. Incomplete and damaged recordings.], [60 of 60 identical on both. Damaged data refused, and the next recording is right.],
    [Replay on the board], [All 100 test and 40 validation recordings from the PC, through all six configurations with the final weights.], [All 4,200 results have exactly the scores of the Python reference, and all filtered samples are identical.],
    [Live gestures], [56 gestures drawn after GO with the final weights, see @live-tests.], [No samples lost. Scores identical to the Python reference every time.], rule),
  caption: [Verification steps. The C simulation and the 60 windows on the board used preliminary weights. The replay used the final ones.],
) <verification>])

= Results
== Recognition
@accuracy and @confusion show all test windows, including idle, with the integer networks. The board gives exactly the same results in the replay. The five windows from one recording are almost copies of each other, so the 95 % interval is calculated by drawing whole recordings again at random.

#figure(
  table(columns: 6, align: (left, left, ..(center,) * 4),
    rule, [*Model*], [*Filter*], [*Accuracy*], [*95 % interval*], [*Per recording*], [*Idle false*], rule,
    ..models.map(m => filters.map(f => {
      let r = if test == none { none } else { row(m, f) }
      ([#upper(m)], [#filter-name.at(f)],
        ..if r == none { (missing[–],) * 4 } else {
          (pct(r.accuracy), [#pct(r.accuracy_interval_95.at(0), digits: 0) to #pct(r.accuracy_interval_95.at(1), digits: 0)],
            pct(r.recording_accuracy, digits: 0), pct(r.idle_false_detections)) })
    })).flatten(), rule),
  caption: [Test session s3. "Per recording" adds the scores of the five windows. "Idle false" is the share of idle windows that were called a gesture.],
) <accuracy>

#let matrix(m, f) = {
  let r = if test == none { none } else { row(m, f) }
  let cell(i, j) = if r == none { table.cell(fill: rgb("#fff6c4"))[] } else {
    let n = r.confusion.at(i).at(j)
    let share = n / calc.max(r.confusion.at(i).sum(), 1)
    table.cell(fill: color.mix((rgb("#2a78d6"), share * 100%), (white, 100% - share * 100%)),
      text(fill: if share > 0.5 { white } else { black }, if n > 0 [#n]))
  }
  let share(x) = if r == none { missing[–] } else { str(calc.round(x * 100)) }
  align(center)[
    #text(7.5pt)[*#upper(m), #filter-name.at(f)*]
    #v(-0.6em)
    #table(columns: (0.36cm,) + (0.405cm,) * 5 + (0.42cm,), rows: 0.36cm, inset: 0pt, align: center + horizon,
      [], ..labels.map(l => text(5.8pt, l.first())), text(5.8pt)[rec.],
      ..range(5).map(i => (text(5.8pt, labels.at(i).first()), ..range(5).map(j => cell(i, j)),
        share(if r == none { 0 } else { r.recall.at(labels.at(i)) }))).flatten(),
      text(5.8pt)[pr.], ..labels.map(l => share(if r == none { 0 } else { r.precision.at(l) })), [])
  ]
}
#place(top, scope: "parent", float: true, clearance: 0.8em, [#figure(
  { show table: set text(6pt)
    grid(columns: (1fr,) * 6, ..models.map(m => filters.map(f => matrix(m, f))).flatten()) },
  kind: image,
  caption: [Confusion matrices for the test session: true class in rows, predicted class in columns (circle, square, triangle, line, idle), number of windows. The last column is recall and the last row precision, in %. #if test == none { missing[Waiting for the final training.] }],
) <confusion>])

*Effect of the filters.* Both networks are 2.8 to 4 points better with a filter than on raw data, and FIR and IIR are almost equal. I cannot be sure of these differences, because the intervals overlap. The random seed also matters: the three seeds give 95.8 to 99.4 % (raw), 96.6 to 98.8 % (FIR) and 95.2 to 100 % (IIR) for the CNN, and 94.4 to 97.8 %, 96.4 to 97.6 % and 93.2 to 98.6 % for the SNN. One reason for the small effect may be that the noise of the still sensor is about 1.5 mg, while the gestures reach 200 to 800 mg.

*Confusions.* The most common mistake is a triangle that is called a square, mainly on raw data (23 of 100 windows for the SNN). Both are closed shapes with corners and the same direction, and the triangles in s3 were drawn with stronger movements than in the training sessions (median peak along y 0.54 g, against 0.32 g in s1 and 0.47 g in s2). In all three CNN configurations, the same idle recording is called a line in all five windows. The SNN has no false detections in the idle recordings.

== Live tests
These tests are separate from the test session (@live-tests). In the normal round I drew five of each class with the FIR filter and two of each with the IIR filter. The only mistake was a circle that the SNN called a triangle. I had stopped a first attempt after three gestures, because the board hit a glass. In that attempt the SNN called one line a square.

#figure(
  table(columns: 4, align: (left, center, center, center),
    rule, [*Test*], [*Gestures*], [*CNN right*], [*SNN right*], rule,
    [Normal, FIR, 2.5 s per shape], [25], [25], [24],
    [Normal, IIR], [10], [10], [10],
    [Fast, 1.6 s per shape], [4], [4], [2],
    [Slow, 3 s per shape], [4], [4], [4],
    [Tilted 25°, IMU side down], [4], [4], [3], rule,
    [Half a gesture], [4], [2 as intended], [4 as intended],
    [Unknown shapes], [5], [0 rejected], [2 as idle], rule),
  caption: [Live tests with both networks on the board. Times and angle are approximate. All but one round use the FIR filter. Fast, slow, tilted and half are one circle, square, triangle and line each.],
) <live-tests>

*Changed execution.* When the gestures were faster, slower or tilted, the CNN was right in all 12 cases and the SNN in 9. It had trouble with the fast square and triangle, and with the tilted square. The spike encoder may be the reason: it can only move one threshold per time step, so it falls behind when the signal changes quickly. In the fast round it was up to 7.5 standard deviations behind the signal (mean of the largest gap in each gesture), against 3.4 in the normal round. Four gestures per test are too few to give an accuracy.

*Half and unknown gestures.* A half gesture often still gets the name of the whole one. The CNN called half a triangle a square and half a line idle. The unknown shapes were a figure eight, a zigzag, a line up and down, a cross and an S. Both networks called the figure eight a square, and the zigzag and the cross a triangle. The CNN also called the other two a triangle, while the SNN answered idle. The system can therefore not be trusted to reject an unknown gesture.

== Time
#let speedup(m) = fixed(us("inference on ARM", m, "fir") / us("inference", m, "fir"), 0)
#let per-second(m) = fixed(calc.round(1e6 / total(m, "fir"), digits: -2), 0)
#figure(
  table(columns: 3, align: (left, right, right),
    rule, [*Step (µs, mean ± standard deviation)*], [*CNN*], [*SNN*], rule,
    [Prepare the window (ARM)], table.cell(colspan: 2, align: center)[#time-sd("prepare window", "ARM", "fir")],
    ..(("transfer window", "Transfer to the accelerator"), ("inference", "Inference in the FPGA")).map(((s, name)) =>
      ([#name], ..("CNN", "SNN").map(m => [#time-sd(s, m, "fir")]))).flatten(),
    [*Sum*], ..("CNN", "SNN").map(m => [*#fixed(total(m, "fir"), 2)*]), rule,
    [Same C++ code on the ARM, −O2], ..("CNN", "SNN").map(m => [#time-sd("inference on ARM", m, "fir")]),
    [Load other weights], ..("CNN", "SNN").map(m => [#time-sd("load weights", m, "fir")]), rule),
  caption: [Time on the board with FIR data, 100 runs per step, one window at a time. FPGA clock 100 MHz, ARM clock 650 MHz. Inference is from the start command until the scores are read, with spike encoding for the SNN.],
) <timing>

The accelerators are about #speedup("CNN") (CNN) and #speedup("SNN") (SNN) times faster than the same code on the ARM (@timing). The CNN is almost four times faster than the SNN. The CNN needs 5,046 cycles and the SNN 21,454 (HLS), because the SNN must go through all its neurons in each of the 160 time steps. The time does not depend on the filter or on the number of spikes, since every neuron is updated in every step.

*Rates.* The sensor gives 99.2 samples per second, the networks use every second one (49.6 per second), and one window is 160 SNN time steps. The calculation could handle about #per-second("CNN") CNN or #per-second("SNN") SNN windows per second. The real limit is the gesture: the live window ends 3.4 s after GO, so there is one prediction per gesture. The filter delay of about 0.1 s moves the signal inside the window but does not make the answer later. After the last sample, the CNN answer is ready in about 112 µs, and the SNN answer, which is calculated after it, in 334 µs (median of 56 live gestures). Sending the two result lines takes 21 ms on average, so the UART is by far the slowest step after the gesture.

== FPGA resources, power and operations
#figure(
  table(columns: 3, align: (left, right, right),
    rule, [], [*CNN*], [*SNN*], rule,
    [Accuracy on s3 with FIR], [#pct(row("cnn", "fir").accuracy)], [#pct(row("snn", "fir").accuracy)],
    [Trained parameters], [2,813], [3,178],
    [Stored parameters], [5,636 bytes], [6,558 bytes],
    [Membrane state], [none], [101 × 32 bits],
    [Weights / input], [16 / 12 bits], [16 / 1 bit],
    [Window], [3.2 s, 160 samples], [3.2 s, 160 steps],
    [Operations per window], [104,560 mult.], [16,160 updates + spikes],
    [Clock cycles (HLS)], [5,046], [21,454],
    [Inference on the board], [#time("inference", "CNN", "fir") µs], [#time("inference", "SNN", "fir") µs],
    [Prepare + transfer + inference], [#fixed(total("CNN", "fir"), 1) µs], [#fixed(total("SNN", "fir"), 1) µs], rule,
    [LUT, of 53,200], [8,399 (20,133)], [7,821 (19,669)],
    [FF, of 106,400], [7,701 (13,753)], [8,226 (9,342)],
    [BRAM18, of 280], [18 (17)], [24 (25)],
    [DSP, of 220], [90 (83)], [2 (2)],
    [Dynamic power, estimate], [0.081 W], [0.089 W],
    [Energy per inference, estimate], [#fixed(0.081 * us("inference", "CNN", "fir"), 1) µJ], [#fixed(0.089 * us("inference", "SNN", "fir"), 1) µJ], rule),
  caption: [CNN and SNN side by side. FPGA clock 100 MHz, one window at a time. The filter runs on the ARM and uses no FPGA resources. FPGA resources are after implementation, with the HLS estimate in brackets.],
) <compare>

Both accelerators are in the same bitstream, and the design meets timing at 100 MHz with 0.545 ns to spare (@compare). The whole design uses 43 % of the LUTs, 22 % of the flip-flops, 16 % of the BRAM and 42 % of the DSP blocks. After implementation, each accelerator needs less than half of the LUTs that HLS estimated. The two use about the same number of LUTs, but the CNN also needs 90 DSP blocks for its multiplications, while the SNN needs 2.

*Power* was not measured. Vivado estimates 1.65 W for the whole chip, of which 1.26 W is the ARM. Energy per inference is the estimated dynamic power of the accelerator times its inference time, so it leaves out the ARM and static power. The power of the two is almost equal, so the CNN needs about four times less energy because it finishes sooner. Vivado gives the estimate low confidence, because it assumes typical switching activity and does not know the real signals.

*Operations and spikes.* The CNN always does 104,560 multiplications per window. The SNN always does 16,160 neuron updates, plus one addition for each spike and each neuron that receives it. #if test == none [#missing[Input and hidden spikes per window, and additions.]] else {
  let r = row("snn", "fir")
  [With FIR data it has #calc.round(r.spikes_per_window.input) input spikes and #fixed(r.spikes_per_window.hidden1 + r.spikes_per_window.hidden2, 0) hidden spikes per window on average, which gives #fixed(r.synaptic_additions, 0) additions.]
} My accelerator does not skip the neurons without spikes, so few spikes do not save time here, and they are not proof of lower energy.

= Discussion and conclusion
*CNN or SNN?* On this board the CNN is about four times faster and has about four times lower estimated energy per inference. The SNN uses 2 instead of 90 DSP blocks for a similar number of LUTs, which matters if the DSP blocks are needed for something else. Both are far faster than needed for one gesture every few seconds. The accuracy is about the same: #pct(row("cnn", "fir").accuracy) for the CNN and #pct(row("snn", "fir").accuracy) for the SNN with the FIR filter, with overlapping intervals. In the small live tests, the CNN also handled fast and tilted gestures better. For this system I prefer the CNN with the FIR filter. The SNN would be the better choice if the FPGA had few free DSP blocks.

*Limitations.*
- One person made all recordings, so nothing is known about other users.
- The FPGA board is moved on a wooden board, not a sensor on the hand.
- The networks always choose one of the five classes. An unknown or half-finished gesture also gets one of these names, because there is no "unknown" answer.
- Recognition starts on a signal. Idle has only been tested after GO, not during a long time without gestures.
- Energy is estimated by Vivado and not measured.

*Improvements.* Recordings from more people would be the most useful next step. An SNN accelerator that only works when there is a spike could make use of the few spikes, and Dynamic Function eXchange could let the two networks share the same area of the FPGA. I did not do the DFX bonus task.

= Use of AI
#missing[I used the AI assistant Claude (Anthropic) throughout the project. It helped plan the work, and it wrote most of the code: the VHDL for the IMU, the two accelerators, the program on the ARM, the PC scripts, the filter design and the training. It also ran the training and the analysis, drew the figures and drafted this report. I recorded all the data, ran the builds in Vivado and Vitis, ran and tested everything on the board, and checked the report.]

#text(7.8pt)[
  *References.* [1] _Mini Project_ brief, SDU 2026. [2] Course lectures 6 (filters), 7 (CNN) and 8 (SNN), SDU 2026. [3] STMicroelectronics, _LSM6DSO32_ datasheet.
]
