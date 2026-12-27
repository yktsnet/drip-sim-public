# rsi_zone

## Idea

When RSI moves a certain distance or more away from neutral (50), aim for a reversal from the overshoot. It is the most basic contrarian hypothesis of oscillators, placed as a reference example of how to run the catalog (textbook dummy values; the kinds in live operation are private).

## Position in the parent category

The introductory example of the `oscillator/` category. It is complete with a single indicator, RSI, and even if other oscillator kinds (e.g. based on stochastics or CCI) are added, they are expected to be separated by the choice of indicator.

## Parameter rationale

- `rsi_period`: 2 points, 14 (the standard default) and 21 (a gentler version with less noise).
- `distance_from_mid`: 20/25/30. 3 points of different strength: 20 reacts quickly but gives more false signals, and 30 reacts slowly but is more certain to be an overshoot.

## Weaknesses and caveats

- In strongly trending markets RSI stays stuck away from neutral, and going contrarian does not work well (because it is a simple kind without a trend filter).
- It is a hypothesis for ranging markets, and false detections increase when it is run alone without combining it with regime judgment.
