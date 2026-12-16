# WS2812 LED transmitter
Pop the GPIO number from FIFO 1 once. Then repeatedly pop 24-bit words from FIFO 1 and send
each one MSB first. Words that are already queued must follow each other with no extra gap: every
bit, including the last bit of a word, must meet the limits. Idle low when no word is queued.

Each bit is a high pulse then a low. Limits in ns:
0: high [250, 550], low [700, 1000]. 1: high [650, 950], low [300, 600].

fclk 700 MHz. The host sets the quantum to 6666667 Hz (150 ns). Output snapping is NOT enabled and you cannot enable it: pins change when your instruction executes.
The host queues the pin and 3 words before your code reads them.
