"""What a copy made for other people leaves out. The owner's folder has no marker file, so nothing changes there."""
from pathlib import Path

PUBLIC = (Path(__file__).resolve().parents[1]/'PUBLIC_EDITION').is_file()
ORDERS = '나눠 쓰는 판에서는 계좌와 잔고 조회까지만 됩니다. 실제 주문은 잠겨 있습니다.'
FEEDS = '나눠 쓰는 판에서는 트레이딩뷰와 시킹알파 글을 읽지 않습니다. 직접 본 내용을 적으면 규칙을 찾아 시험합니다.'
