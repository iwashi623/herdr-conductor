# メインの受け入れ

完了の報告を受けたら、次の手順を TODO に写す。

1. `results/<名前>.md` と `results/<名前>.evidence.md` を読む
2. `conductor:prove-it-works` を `args` にワーカー名を入れて読み、受け取る人と同じ形で自分でも確かめる
3. 契約があれば `check.py --by main` を実行する。足りなければ `--reject` する
4. 差し戻しが2回続いたら `conductor:attack-the-premise` を読み、前提を記録してから次へ進む
5. 人への指摘や失敗があれば `conductor:correct` を読んで記録に落とす
6. 人に伝える。「目的」「最小の変更」「確かめたこと」「確かめていないこと」「使った原則」を1〜2行ずつ
