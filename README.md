# 削除済みユーザーのGoogle Calendar予定一括削除ツール

## 概要
Google Workspaceで削除済みユーザーが作成した孤立した予定（orphaned events）を検出・削除するPythonスクリプトです。

## 問題の背景
Google Workspaceでユーザーを削除すると、そのユーザーが主催していた予定は「主催者なしの予定」となり、以下の問題が発生します：
- 参加者のカレンダーに予定が残り続ける
- 会議室などのリソースが予約されたままになる
- 管理コンソールから一括削除できない

## 解決方法

### 方法1: Domain-wide Delegation を使用した一括削除（推奨）
このリポジトリのスクリプトを使用して、削除済みユーザーの予定を自動的に検出・削除できます。

### 方法2: 管理コンソールでの予防策
削除前にユーザーの予定を移行またはキャンセル：
1. Google管理コンソール → アプリ → Google Workspace → カレンダー
2. 「予定を管理」→「予定の移行」または「予定のキャンセル」
3. 削除予定のユーザーを選択して実行

## セットアップ手順

### 1. Google Cloud Console での準備

1. [Google Cloud Console](https://console.cloud.google.com) にアクセス
2. 新しいプロジェクトを作成または既存のプロジェクトを選択
3. Calendar API を有効化：
   - 「APIとサービス」→「ライブラリ」
   - 「Google Calendar API」を検索して有効化

### 2. サービスアカウントの作成

1. 「APIとサービス」→「認証情報」
2. 「認証情報を作成」→「サービスアカウント」
3. サービスアカウント名を入力（例：calendar-cleanup）
4. 作成後、サービスアカウントの詳細画面へ
5. 「キー」タブ →「鍵を追加」→「新しい鍵を作成」→ JSON形式
6. ダウンロードしたJSONファイルを `service-account-key.json` として保存

### 3. Domain-wide Delegation の設定

1. サービスアカウントの「詳細」タブでクライアントIDをコピー
2. [Google Admin Console](https://admin.google.com) にアクセス
3. セキュリティ → アクセスとデータ管理 → APIの制御
4. 「ドメイン全体の委任を管理」をクリック
5. 「新しく追加」をクリック
6. クライアントIDを入力
7. OAuth スコープに以下を追加：
   ```
   https://www.googleapis.com/auth/calendar
   https://www.googleapis.com/auth/admin.directory.user.readonly
   ```

### 4. Python環境のセットアップ

```bash
# 仮想環境の作成（推奨）
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

# 必要なパッケージのインストール
pip install -r requirements.txt
```

### 5. スクリプトの設定

`delete_orphaned_events.py` を編集：

```python
# 設定セクションを編集
SERVICE_ACCOUNT_FILE = 'service-account-key.json'  # サービスアカウントキーファイル
DOMAIN = 'your-company.com'  # あなたのドメイン
ADMIN_EMAIL = 'admin@your-company.com'  # 管理者メールアドレス
DRY_RUN = True  # テストモード（Falseで実際に削除）
```

## 使用方法

### 基本的な使用

1. テストモードで実行（削除せずに確認のみ）：
```bash
python delete_orphaned_events.py
```

2. 実際に削除を実行：
```python
# delete_orphaned_events.py を編集
DRY_RUN = False  # テストモードを無効化
```

### 処理対象の指定

スクリプト内の `main()` 関数で処理対象を指定：

```python
# 特定のユーザーのみ処理
target_users = [
    'user1@your-company.com',
    'user2@your-company.com',
]

# または全ユーザーを処理
active_users = cleaner.get_active_users()
target_users = list(active_users)
```

## 出力

- コンソールに処理状況をリアルタイム表示
- `orphaned_events_report.csv` に処理結果を保存
  - 検出された孤立イベント
  - 削除成功/失敗の状態
  - 削除済みユーザーの一覧

## 注意事項

1. **削除は取り消せません**：本番環境で実行する前に必ずテストモード（DRY_RUN=True）で確認
2. **API制限**：大量のイベントを処理する場合、Google APIの制限に注意
3. **処理時間**：ユーザー数やイベント数により処理に時間がかかる場合があります
4. **権限**：実行者は Google Workspace の特権管理者権限が必要

## トラブルシューティング

### よくあるエラー

1. **認証エラー**
   - サービスアカウントキーファイルのパスを確認
   - Domain-wide Delegation が正しく設定されているか確認

2. **権限エラー**
   - 管理者アカウントのメールアドレスが正しいか確認
   - OAuth スコープが正しく設定されているか確認

3. **API制限エラー**
   - `RATE_LIMIT_DELAY` を増やして実行速度を調整

## ライセンス
MIT