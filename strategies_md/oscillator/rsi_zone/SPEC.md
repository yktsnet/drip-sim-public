# rsi_zone

## Idea

When RSI moves at least a set distance away from neutral (50), trade the reversal of the overshoot. This is the most basic contrarian hypothesis for oscillators, included as a reference example of how to run the catalog (textbook dummy values; the kinds in live operation are private).

## Position in the parent category

The introductory example of the `oscillator/` category. It needs only RSI, so if other oscillator kinds (e.g. based on stochastics or CCI) are added, the choice of indicator should keep them distinct.

## Parameter rationale

- `rsi_period`: two values, 14 (the standard default) and 21 (smoother, with less noise).
- `distance_from_mid`: 20/25/30. Three strengths: 20 reacts quickly but gives more false signals, and 30 reacts slowly but is more likely to be a real overshoot.

## Weaknesses and caveats

- In strong trends RSI stays pinned away from neutral, and contrarian entries work poorly (this simple kind has no trend filter).
- The hypothesis targets ranging markets, so running it alone, without regime judgment, increases false signals.
