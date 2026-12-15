# Windows と VS Code で始める

1. ZIPを展開し、dev.py と AGENTS.md が見える domain_memory フォルダーをVS Codeで開く。little_agentとは別フォルダーに置ける。
2. VS Codeのターミナルで次を実行する。pyがない場合は python dev.py を試す。Python 3.10以上が必要。

```powershell
py -3 dev.py
```

初回は .venv を作成する。既存環境があれば再利用する。インターネットアクセスやAPIキーは不要。PowerShellでActivate.ps1を実行する必要はない。仮想環境は標準ライブラリ専用でpipを含まない。VS CodeのPython拡張でインタープリターを選ぶ場合は .venv 内の Scripts フォルダーにある python.exe を選ぶ。

3. テスト16件が成功し、デモが UNKNOWN、OK、NG の順で完了したら、基準版をGitで記録する。下の例は親ディレクトリを含めGit管理外の新規プロジェクトを想定する。既存リポジトリ内なら git init を省略し、そのリポジトリの運用を使う。

```powershell
git init
git add .gitignore AGENTS.md START_HERE.md README.md Memory_Guide.html dev.py demo.py learn.py memory.py server.py examples tests
git status --short
```

想定したファイルだけであることを確認してコミットする。作者名とメールの設定が求められたら、このプロジェクトで使う値を git config --local user.name と git config --local user.email に設定する。リモートへの送信は不要。

```powershell
git commit -m "Baseline domain memory v0.1"
```

4. Codexサイドバーの新しいチャットで依頼する。

> AGENTS.mdとREADME.mdを読み、dev.pyで開発環境を確認してください。コードは変更せず、実行したテストとデモ結果、現状で学習できるもの、次に追加すべき回帰テストを日本語で報告してください。

5. 開発を始めるときの最初の依頼例

> 同じ「CD」という子見出しが「設計」と「測定結果」の両方にある入力を想定し、親見出し込みの対応、列移動、親見出し欠落、候補の重複を試すテストを追加してください。曖昧ならUNKNOWN、正しい実測が1つならその位置を返すことを確認してください。失敗した場合だけ最小限の実装修正を行い、全テストを再実行してください。

## 連携を試すとき

README.mdのMCP設定先は little_agent 側。Codexでソースを開発するときにはこの登録は不要。別の場所に配置したまま接続する場合、examples/mcp.json の command にこの環境の python.exe、args のサーバーとDBにそれぞれ絶対パスを指定する。WindowsのJSONではパスの区切りに / が使える。デモDBと業務DBは別名にする。
