# SK6812 RGBW LED transmitter
Pop the GPIO number from FIFO 1 once. Then repeatedly pop 32-bit words from FIFO 1 and send
each one MSB first. Words that are already queued must follow each other with no extra gap: every
bit, including the last bit of a word, must meet the limits. Idle low when no word is queued.

Each bit is a high pulse then a low. Limits in ns:
0: high [150, 450], low [750, 1050]. 1: high [450, 750], low [450, 750].

fclk 700 MHz. The host sets the quantum to 6666667 Hz (150 ns). Output snapping is NOT enabled and you cannot enable it: pins change when your instruction executes.
The host queues the pin and 3 words before your code reads them.
