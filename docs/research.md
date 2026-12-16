# 旧研究・実験の入口

旧計画は停止中です。下記は移行前の案内を保存したもので、フェーズ番号は旧体系です。現行の開発手順は [README](../README.md)、評価の隔離は [開発基準](../AGENTS.md) に従ってください。旧実験の入力・採点・結果を新実験で開かないでください。

Phase 3以降と家庭版は `research/` を作業ディレクトリとしていました。相対配置と保存済み記録を維持しています。

| 目的 | 参照先 |
| --- | --- |
| Phase 3A〜3Hの手順と報告 | [研究時点のREADME](../research/README.md) |
| Phase 4A・4B、4C、4D | [4A・4B](../research/README_phase4ab.md)、[4C](../research/README_phase4c.md)、[4D](../research/README_phase4d.md) |
| 家庭版の合成案件を試す | [家庭版の起動手順](../research/HOME_START.md)、[対話の手順](../research/HOME_DIALOG.md) |
| 保存済みの評価や検証記録を読む | [実験結果](../research/results/) |

プロジェクト直下から研究側の回帰テストを実行する場合は `python dev.py --research` を使います。個別の実験手順にあるコマンドは、先に `cd research` してから実行します。作成済みの仮想環境を使う場合、Windowsでは `..\.venv\Scripts\python.exe`、Linuxでは `../.venv/bin/python` を各コマンドの `python` に指定できます。

一部の再検証には、対応する保存ファイルの読み取り権限や little_agent の実行環境が必要です。little_agent を使う実験は、`domain_memory` と `little_agent` が同じ親フォルダーにある構成を想定しています。過去の作業ツリーの同一性を検査する実験には、記録した時点のファイル構成とGit差分が必要です。
