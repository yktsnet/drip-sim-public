# VHS demo: drip-sim
# To generate, run at the repo root: `nix-shell -p vhs "python3.withPackages(ps: with ps; [pandas numpy pyarrow pyyaml])" --run 'vhs examples/sample/demo.tape'`
# What to show: s2 mechanically generates strategy files from PARAMS_GRID (the source of the Cartesian product) in template.py
# Target length: about 10 seconds

Output examples/sample/demo.gif

Set FontSize 18
Set Width 1000
Set Height 600
Set Theme "Catppuccin Mocha"
Set TypingSpeed 20ms

Hide
Type "export DRIP_SIM_DATA=/tmp/drip-sim-demo"
Enter
Type "rm -rf /tmp/drip-sim-demo"
Enter
Type "clear"
Enter
Show

Type "# PARAMS_GRIDの直積展開から戦略ファイルが生成される"
Enter
Sleep 500ms

Type "cat strategies_md/oscillator/rsi_zone/template.py | grep -A3 PARAMS_GRID"
Enter
Sleep 2500ms

Type "ls $DRIP_SIM_DATA/strategies/rsi_zone/"
Enter
Sleep 1500ms

Type@12ms "python3 bt.py s2"
Enter
Sleep 2000ms

Type "ls $DRIP_SIM_DATA/strategies/rsi_zone/"
Enter
Sleep 3000ms
