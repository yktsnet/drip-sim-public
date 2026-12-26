# drip-sim

@context/conventions.md
@context/structure.md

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
