#!/usr/bin/env python3
"""
削除済みユーザーの孤立したGoogle Calendar予定を一括削除するスクリプト

このスクリプトは、Google Workspace環境で削除済みユーザーが作成した
孤立した予定（orphaned events）を検出して削除します。

必要な準備:
1. Google Cloud Consoleでプロジェクトを作成
2. Calendar APIを有効化
3. サービスアカウントを作成し、Domain-wide Delegation（ドメイン全体委任）を設定
4. Google Admin Consoleで、サービスアカウントに以下のスコープを付与:
   - https://www.googleapis.com/auth/calendar
   - https://www.googleapis.com/auth/admin.directory.user.readonly
"""

import os
import time
from datetime import datetime
from typing import List, Dict, Optional
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

# 設定
SERVICE_ACCOUNT_FILE = 'service-account-key.json'  # サービスアカウントのキーファイルパス
DOMAIN = 'your-domain.com'  # あなたのGoogle Workspaceドメイン
ADMIN_EMAIL = 'admin@your-domain.com'  # 管理者のメールアドレス

# APIスコープ
SCOPES = [
    'https://www.googleapis.com/auth/calendar',
    'https://www.googleapis.com/auth/admin.directory.user.readonly'
]

# 処理設定
BATCH_SIZE = 50  # 一度に処理するイベント数
RATE_LIMIT_DELAY = 0.5  # APIコール間の遅延（秒）
DRY_RUN = True  # Trueの場合、実際の削除は行わない（テストモード）


class OrphanedEventsCleaner:
    """削除済みユーザーの孤立したイベントを削除するクラス"""
    
    def __init__(self, service_account_file: str, admin_email: str, domain: str):
        """
        初期化
        
        Args:
            service_account_file: サービスアカウントのキーファイルパス
            admin_email: 管理者のメールアドレス
            domain: Google Workspaceドメイン
        """
        self.domain = domain
        self.admin_email = admin_email
        self.deleted_users = set()
        self.processed_events = []
        self.failed_events = []
        
        # サービスアカウント認証情報を作成
        self.credentials = service_account.Credentials.from_service_account_file(
            service_account_file,
            scopes=SCOPES
        )
        
        # 管理者として認証（Directory APIアクセス用）
        admin_credentials = self.credentials.with_subject(admin_email)
        self.directory_service = build('admin', 'directory_v1', credentials=admin_credentials)
        
    def get_active_users(self) -> set:
        """
        現在アクティブなユーザーのメールアドレスリストを取得
        
        Returns:
            アクティブユーザーのメールアドレスのセット
        """
        print("アクティブユーザーリストを取得中...")
        active_users = set()
        
        try:
            page_token = None
            while True:
                results = self.directory_service.users().list(
                    domain=self.domain,
                    maxResults=500,
                    pageToken=page_token
                ).execute()
                
                users = results.get('users', [])
                for user in users:
                    active_users.add(user['primaryEmail'].lower())
                
                page_token = results.get('nextPageToken')
                if not page_token:
                    break
                    
                time.sleep(RATE_LIMIT_DELAY)
                
        except HttpError as error:
            print(f"ユーザーリスト取得エラー: {error}")
            
        print(f"アクティブユーザー数: {len(active_users)}")
        return active_users
    
    def check_orphaned_event(self, event: Dict, active_users: set) -> bool:
        """
        イベントが孤立しているかチェック
        
        Args:
            event: カレンダーイベント
            active_users: アクティブユーザーのセット
            
        Returns:
            孤立したイベントの場合True
        """
        # 主催者情報を取得
        organizer = event.get('organizer', {})
        organizer_email = organizer.get('email', '').lower()
        
        # 主催者がいない、または削除済みユーザーの場合
        if not organizer_email:
            return True
            
        if organizer_email not in active_users:
            # リソースカレンダーやグループカレンダーは除外
            if not organizer_email.endswith('@resource.calendar.google.com') and \
               not organizer_email.endswith('@group.calendar.google.com'):
                self.deleted_users.add(organizer_email)
                return True
                
        return False
    
    def scan_calendar(self, calendar_id: str, active_users: set) -> List[Dict]:
        """
        指定カレンダーから孤立したイベントを検出
        
        Args:
            calendar_id: カレンダーID（ユーザーのメールアドレス）
            active_users: アクティブユーザーのセット
            
        Returns:
            孤立したイベントのリスト
        """
        orphaned_events = []
        
        try:
            # カレンダーサービスを作成（対象ユーザーとして）
            user_credentials = self.credentials.with_subject(calendar_id)
            calendar_service = build('calendar', 'v3', credentials=user_credentials)
            
            # 現在以降のイベントを取得
            now = datetime.utcnow().isoformat() + 'Z'
            page_token = None
            
            while True:
                events_result = calendar_service.events().list(
                    calendarId='primary',
                    timeMin=now,
                    maxResults=250,
                    singleEvents=True,
                    orderBy='startTime',
                    pageToken=page_token
                ).execute()
                
                events = events_result.get('items', [])
                
                for event in events:
                    if self.check_orphaned_event(event, active_users):
                        orphaned_events.append({
                            'calendar_id': calendar_id,
                            'event_id': event.get('id'),
                            'summary': event.get('summary', '(タイトルなし)'),
                            'start': event.get('start', {}).get('dateTime', event.get('start', {}).get('date')),
                            'organizer': event.get('organizer', {}).get('email', '(不明)'),
                            'attendees': len(event.get('attendees', []))
                        })
                
                page_token = events_result.get('nextPageToken')
                if not page_token:
                    break
                    
                time.sleep(RATE_LIMIT_DELAY)
                
        except HttpError as error:
            if error.resp.status != 403:  # アクセス権限エラー以外
                print(f"カレンダー {calendar_id} のスキャンエラー: {error}")
                
        return orphaned_events
    
    def delete_event(self, calendar_id: str, event_id: str) -> bool:
        """
        指定イベントを削除
        
        Args:
            calendar_id: カレンダーID
            event_id: イベントID
            
        Returns:
            削除成功の場合True
        """
        if DRY_RUN:
            print(f"  [DRY RUN] 削除予定: {event_id}")
            return True
            
        try:
            user_credentials = self.credentials.with_subject(calendar_id)
            calendar_service = build('calendar', 'v3', credentials=user_credentials)
            
            calendar_service.events().delete(
                calendarId='primary',
                eventId=event_id
            ).execute()
            
            print(f"  削除成功: {event_id}")
            return True
            
        except HttpError as error:
            print(f"  削除失敗: {event_id} - {error}")
            return False
    
    def process_user_calendars(self, user_emails: List[str]):
        """
        指定ユーザーのカレンダーから孤立したイベントを削除
        
        Args:
            user_emails: 処理対象ユーザーのメールアドレスリスト
        """
        # アクティブユーザーリストを取得
        active_users = self.get_active_users()
        
        total_orphaned = 0
        total_deleted = 0
        
        for user_email in user_emails:
            print(f"\n処理中: {user_email}")
            
            # 孤立したイベントを検出
            orphaned_events = self.scan_calendar(user_email, active_users)
            
            if orphaned_events:
                print(f"  孤立したイベント数: {len(orphaned_events)}")
                total_orphaned += len(orphaned_events)
                
                # イベントを削除
                for event in orphaned_events:
                    print(f"  - {event['summary']} ({event['start']}) - 主催者: {event['organizer']}")
                    
                    if self.delete_event(user_email, event['event_id']):
                        total_deleted += 1
                        self.processed_events.append(event)
                    else:
                        self.failed_events.append(event)
                    
                    time.sleep(RATE_LIMIT_DELAY)
            else:
                print("  孤立したイベントなし")
        
        # 結果サマリー
        print("\n" + "="*50)
        print("処理完了サマリー")
        print("="*50)
        print(f"検出された孤立イベント: {total_orphaned}")
        print(f"削除されたイベント: {total_deleted}")
        print(f"削除失敗: {len(self.failed_events)}")
        print(f"削除済みユーザー数: {len(self.deleted_users)}")
        
        if self.deleted_users:
            print("\n削除済みユーザーリスト:")
            for user in sorted(self.deleted_users):
                print(f"  - {user}")
    
    def export_results(self, output_file: str = 'orphaned_events_report.csv'):
        """
        処理結果をCSVファイルにエクスポート
        
        Args:
            output_file: 出力ファイル名
        """
        import csv
        
        with open(output_file, 'w', newline='', encoding='utf-8') as csvfile:
            fieldnames = ['calendar_id', 'event_id', 'summary', 'start', 'organizer', 'attendees', 'status']
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            
            writer.writeheader()
            
            for event in self.processed_events:
                event['status'] = 'deleted' if not DRY_RUN else 'would_delete'
                writer.writerow(event)
            
            for event in self.failed_events:
                event['status'] = 'failed'
                writer.writerow(event)
        
        print(f"\nレポートを出力しました: {output_file}")


def main():
    """メイン処理"""
    
    print("削除済みユーザーの孤立したカレンダー予定削除ツール")
    print("="*50)
    
    # サービスアカウントファイルの存在確認
    if not os.path.exists(SERVICE_ACCOUNT_FILE):
        print(f"エラー: サービスアカウントファイル '{SERVICE_ACCOUNT_FILE}' が見つかりません")
        print("Google Cloud Consoleからサービスアカウントキーをダウンロードしてください")
        return
    
    # クリーナーインスタンスを作成
    cleaner = OrphanedEventsCleaner(
        service_account_file=SERVICE_ACCOUNT_FILE,
        admin_email=ADMIN_EMAIL,
        domain=DOMAIN
    )
    
    # 処理対象ユーザーを指定
    # 全ユーザーを処理する場合は、get_active_users()の結果を使用
    # ここでは例として特定のユーザーを指定
    target_users = [
        # 'user1@your-domain.com',
        # 'user2@your-domain.com',
    ]
    
    # 全ユーザーを処理する場合（コメントアウトを解除）
    # active_users = cleaner.get_active_users()
    # target_users = list(active_users)
    
    if not target_users:
        print("\n処理対象ユーザーを指定してください")
        print("target_users リストにユーザーのメールアドレスを追加するか、")
        print("全ユーザーを処理するコードのコメントアウトを解除してください")
        return
    
    print(f"\nドライランモード: {'有効' if DRY_RUN else '無効'}")
    if DRY_RUN:
        print("（実際の削除は行われません）")
    else:
        response = input("\n本当に削除を実行しますか？ (yes/no): ")
        if response.lower() != 'yes':
            print("処理を中止しました")
            return
    
    # 処理実行
    cleaner.process_user_calendars(target_users)
    
    # 結果をCSVにエクスポート
    cleaner.export_results()


if __name__ == "__main__":
    main()