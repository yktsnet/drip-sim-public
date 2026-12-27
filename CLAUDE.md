# drip-sim

## Identity (One-sentence Definition)

汎用部分 = 複数戦略候補を横断探索しエントリー率・DD・Recovery Factorで継続的に選抜するS1b〜S8のバックテストパイプライン。
固有部分 = 戦略kindの実カタログ・実運用パラメータ・成績（`strategies_md/`は規約のみ公開、中身はダミーkind1つ）。

このリポは非公開の研究リポからパイプラインの仕組みだけを反映した写しである。変更は非公開側で行い、ここでは直接作業しない。

検証の枠組み・作法を見せるcloneリファレンスであり、答え（戦略の中身）はリポ外に置く。パッケージ配布(PyPI)は行わない — このリポを`pip import`する実利用者が存在しないため。

## Invariants

- `core/`・`lib/`にドメインのエッジ（具体的な戦略ロジック）を置かない。戦略の中身は`strategies_md/`配下のkindにのみ存在する。
- `strategies_md/`には教科書的なダミーkind(`oscillator/rsi_zone`)のみを置く。実カタログ・実運用パラメータ・成績を持ち込まない。
- パイプライン本体(`core/`, `lib/`, `bt.py`)は個々の戦略kindの中身をimportしない（`s2_gen_strategies`が`template.py`を動的に読み込む一方向依存）。
- ファイル書き込みはatomic。パス解決は`lib/env_paths`経由でハードコード禁止。詳細はREADME.md「Scope」に従う。

## データフロー

```
JSONL bars ──s1_export_parquet──▶ parquet(year=YYYY/MM.parquet)
                                        │
                          s1_enrich_parquet（特徴量焼き込み）
                                        │
        strategies_md/<kind>/template.py ──s2_gen_strategies──▶ strategies/<kind>/<slug>.py
                                        │
                          s3_calc_positions（entry_flag/buy_sell/trend_dir）
                                        │
                          s4_ban_build（エントリー率 + 重複排除）
                                        │
                          s5_position_engine（TP/SL/EOD判定）
                                        │
                          s6_position_pips（pips_net付与）
                                        │
                          s7_position_summary（月次/四半期/年次）
                                        │
                          s8_strategy_rank（DDフィルタ + ランキング）
```

`bt.py`が上記を配線する層。各段は`core/<stage>.py`として独立実行可能で、`bt.py <stage>`はサブプロセス起動の薄いラッパ。`strategies_md/`は`core/`・`lib/`から一方向にしか参照されず、逆にパイプライン本体が個々の戦略kindの中身を知ることはない。

## 規約

- パス解決はすべて`lib/env_paths`経由。`DRIP_SIM_DATA`（既定`~/drip_sim_data`）を起点に`bt_data/`・`parquet_data/`・`strategies/`・`logs/`を導出する。ハードコード禁止。
- ファイル書き込みはatomic（`.tmp`へ書いてから`os.replace`）を基本とする。中断時に壊れた出力を残さない。
- `import/feature_registry.yaml`は手書き固定ファイル。自動生成・上書きはしない。S1cが焼き込む特徴量とS2の依存チェックの単一情報源。
- `lib/features.py`の特徴量関数は右寄せ（時点tの値はt以前のデータのみ使用）で、列名はインジケータ名+パラメータのスネーク記法（例: `rsi14`, `bb_upper_20_2p0`）。命名規則は各関数のdocstringに明記する。
- 戦略の`template.py`は標準ライブラリ + pandas/numpyのみimportし、外部設定ファイル参照や動的な`PARAMS_GRID`生成は禁止（`strategies_md/HOWTO.md`の制約）。S2が読むのは`template.py`のみで、`SPEC.md`は人間向けドキュメント。
- `apply_entry_flag`は`entry_flag`(bool)/`buy_sell`('BUY'/'SELL'/pd.NA)/`trend_dir`('UP'/'DOWN'/pd.NA)の3カラムを書く契約。BUY/SELL両方向を1関数内で扱い、同一バーで両条件が成立する場合はここで排他化する。
- エントリーは1本ずらしの次バーで判定する設計（先読みバイアスを避けるため）。EOD強制決済もパイプライン側が持つ。
- テストは`tests/test_{module}.py`が`core/{module}.py`・`lib/{module}.py`に1対1対応する。pytest、合成データのみを使い実データ・ネットワーク・特定の実行環境に依存しない。
- 各stageスクリプトは`core/<name>.py`として単独実行可能（`python3 core/s5_position_engine.py --help`）。`bt.py`はこれらをサブプロセスとして束ねるだけで、ロジックを持たない。

## 保証

`lib/`・`core/`・`bt.py` の関数と CLI、書き出すファイル（parquet・yaml・csv）の列と値が約束することは、守るテストの直前に `# Guarantee: <英文1文>` で書く。外から観測できない内部の処理（テストが直接呼んでいても）、対話メニューの見た目、手で確かめる操作は保証にしない。

- 保証を足す・変える・消す前に、英文と日本語訳を Issue の保証節に置き、user の承認を受ける
- コメントを直したら `python3 .claude/scripts/guarantees.py list --write` で `docs/guarantees.md` を書き出す。手で直さない
- commit の前に `python3 .claude/scripts/guarantees.py changed` を実行し、承認していない既存の保証が出たら user に聞く

## Commands

```bash
# 依存インストール
pip install -r requirements.txt

# 合成サンプルデータを生成してパイプラインを一通り実行
python3 examples/sample/generate_data.py
DRIP_SIM_DATA=/tmp/drip-sim-demo python3 bt.py all
```

## Verification

```bash
PYTHONPATH=. pytest -q
```

pandas/pyarrow等が環境にない場合:

```bash
nix-shell -p "python3.withPackages(ps: with ps; [pandas numpy pyarrow pyyaml pytest])" --run "PYTHONPATH=. pytest -q"
```
