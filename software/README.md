# Software

- `board/`: Vitis application for the ZYNQ processing system (acquisition, control, UART output).
- `host/`: PC scripts for recording data, replaying recordings and logging UART output.

Each UART result must contain the model, the predicted gesture and a timestamp
or sequence number. The active filter must be logged.
