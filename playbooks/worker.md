# ワーカーの進め方

始めるときに、次の手順を TODO に写す。

1. 指示書を読み、目的と `## 最小の変更` を自分の言葉で1〜2行にする
2. 手作業を始める前に `conductor:build-the-lever` を読む
3. 作る。判断は `conductor:decision-log` の表に残す
4. `conductor:prove-it-works` を読み、`## 確かめ方` のとおりに確かめて `results/<名前>.evidence.md` を書く
5. commit し、契約があれば `check.py --by worker` を通す
6. `results/<名前>.md` を書く。見出しは「目的」「最小の変更」「やったこと」「確かめていないこと」「使った原則」
7. メインに報告する

差し戻しが2回続いたら、直す前に `conductor:attack-the-premise` を読む。
