"""Generate 4 KakaoTalk-ready Korean card news PNGs (1080x1350) for Sales DM Copilot."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

from PIL import Image, ImageDraw, ImageFont

WIDTH = 1080
HEIGHT = 1350

FONT_REG_PATH = Path(r"C:\Windows\Fonts\malgun.ttf")
FONT_BOLD_PATH = Path(r"C:\Windows\Fonts\malgunbd.ttf")
OUT_DIR = Path(__file__).resolve().parent.parent / "outputs" / "card_news"

# Color palette (clean executive slate + royal navy/blue)
NAVY_DARK = (15, 23, 42)
NAVY = (30, 58, 138)
BLUE = (29, 78, 216)
BLUE_LIGHT = (239, 246, 255)
BLUE_BORDER = (191, 219, 254)
SLATE_BG = (248, 250, 252)
SLATE_BORDER = (226, 232, 240)
SLATE_MUTED = (100, 116, 139)
SLATE_BODY = (51, 65, 85)
WHITE = (255, 255, 255)
EMERALD_BG = (236, 253, 245)
EMERALD_BORDER = (167, 243, 208)
EMERALD_TEXT = (6, 95, 70)
AMBER_BG = (254, 249, 195)
AMBER_TEXT = (146, 64, 14)


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    path = FONT_BOLD_PATH if bold else FONT_REG_PATH
    return ImageFont.truetype(str(path), size=size)


def wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
) -> list[str]:
    """Wrap Korean/English text cleanly by measuring exact pixel widths."""
    lines: list[str] = []
    for paragraph in text.splitlines():
        if not paragraph.strip():
            lines.append("")
            continue
        words = paragraph.split(" ")
        current = ""
        for word in words:
            candidate = word if not current else f"{current} {word}"
            if draw.textlength(candidate, font=font) <= max_width:
                current = candidate
            else:
                if current:
                    lines.append(current)
                    current = word
                else:
                    # Break an extra-long token character-by-character (e.g., URL)
                    buf = ""
                    for ch in word:
                        if draw.textlength(buf + ch, font=font) <= max_width:
                            buf += ch
                        else:
                            lines.append(buf)
                            buf = ch
                    current = buf
        if current:
            lines.append(current)
    return lines


def draw_wrapped(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int],
    max_width: int,
    line_height: int,
) -> int:
    """Draw wrapped text and return final Y coordinate."""
    x, y = xy
    for line in wrap_text(draw, text, font, max_width):
        if line:
            draw.text((x, y), line, font=font, fill=fill)
        y += line_height
    return y


def draw_round_card(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    radius: int = 24,
    fill: tuple[int, int, int] = WHITE,
    outline: tuple[int, int, int] | None = SLATE_BORDER,
    outline_width: int = 2,
    shadow: bool = True,
) -> None:
    x1, y1, x2, y2 = box
    if shadow:
        draw.rounded_rectangle(
            (x1 + 3, y1 + 6, x2 + 3, y2 + 6),
            radius=radius,
            fill=(226, 232, 240),
        )
    draw.rounded_rectangle(
        box,
        radius=radius,
        fill=fill,
        outline=outline,
        width=outline_width if outline else 0,
    )


def draw_pill(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
    bg: tuple[int, int, int],
    fg: tuple[int, int, int],
    border: tuple[int, int, int] | None = None,
    pad_x: int = 20,
    pad_y: int = 10,
) -> tuple[int, int, int, int]:
    x, y = xy
    tw = int(draw.textlength(text, font=font))
    bbox = font.getbbox(text)
    th = bbox[3] - bbox[1]
    box = (x, y, x + tw + pad_x * 2, y + th + pad_y * 2 + 4)
    draw.rounded_rectangle(
        box,
        radius=(box[3] - box[1]) // 2,
        fill=bg,
        outline=border,
        width=2 if border else 0,
    )
    draw.text((x + pad_x, y + pad_y - 1), text, font=font, fill=fg)
    return box


def create_base_canvas(page_num: int, total_pages: int = 4, dark_header: bool = False) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (WIDTH, HEIGHT), SLATE_BG)
    draw = ImageDraw.Draw(img)

    # Top progress bar
    bar_w = int(WIDTH * (page_num / total_pages))
    draw.rectangle((0, 0, WIDTH, 10), fill=SLATE_BORDER)
    draw.rectangle((0, 0, bar_w, 10), fill=BLUE)

    if dark_header:
        draw.rectangle((0, 10, WIDTH, 445), fill=NAVY_DARK)
        # Subtle decorative accent strip
        draw.rectangle((0, 440, WIDTH, 448), fill=BLUE)

    # Top brand tag & page badge
    f_brand = load_font(22, bold=True)
    f_page = load_font(22, bold=True)
    if dark_header:
        draw_pill(draw, (72, 54), "SALES DM COPILOT  |  PROTOTYPE", f_brand, (30, 41, 59), (147, 197, 253), (59, 130, 246))
        draw_pill(draw, (WIDTH - 190, 54), f"0{page_num} / 0{total_pages}", f_page, (30, 58, 138), WHITE)
    else:
        draw_pill(draw, (72, 50), "SALES DM COPILOT", f_brand, BLUE_LIGHT, BLUE, BLUE_BORDER)
        draw_pill(draw, (WIDTH - 190, 50), f"0{page_num} / 0{total_pages}", f_page, NAVY_DARK, WHITE)

    # Bottom footer dots & brand caption
    f_foot = load_font(21, bold=False)
    draw.text((72, HEIGHT - 76), "Sales DM Copilot · 팀 피드백용 프리뷰", font=f_foot, fill=SLATE_MUTED)
    dot_start_x = WIDTH - 72 - (total_pages * 26)
    dot_y = HEIGHT - 64
    for idx in range(1, total_pages + 1):
        cx = dot_start_x + (idx - 1) * 28
        if idx == page_num:
            draw.rounded_rectangle((cx - 8, dot_y - 7, cx + 16, dot_y + 7), radius=7, fill=BLUE)
        else:
            draw.ellipse((cx - 6, dot_y - 6, cx + 6, dot_y + 6), fill=(203, 213, 225))

    return img, draw


def build_card_1() -> Path:
    img, draw = create_base_canvas(1, dark_header=True)
    f_hero = load_font(54, bold=True)
    f_sub = load_font(28, bold=False)
    f_sec = load_font(26, bold=True)
    f_body = load_font(25, bold=False)
    f_kpi_lbl = load_font(24, bold=True)
    f_kpi_num = load_font(48, bold=True)
    f_kpi_desc = load_font(23, bold=False)

    draw.text((72, 138), "영업 현장의 반자동 시트를", font=f_hero, fill=WHITE)
    draw.text((72, 208), "원클릭 DM 코파일럿으로", font=f_hero, fill=(96, 165, 250))
    draw_wrapped(
        draw,
        (72, 292),
        "기존 구글시트 영업DB의 핵심만 추려 만든 1차 배포본입니다.\nPC와 모바일에서 직접 써보시고 피드백 부탁드립니다.",
        f_sub,
        (203, 213, 225),
        WIDTH - 144,
        42,
    )

    # Intent Card
    draw_round_card(draw, (72, 488, WIDTH - 72, 742))
    draw_pill(draw, (108, 520), "개발 의도", load_font(21, bold=True), BLUE_LIGHT, BLUE, BLUE_BORDER, pad_x=16, pad_y=8)
    draw.text((254, 524), "왜 과감히 기능을 다이어트했나요?", font=f_sec, fill=NAVY_DARK)
    draw_wrapped(
        draw,
        (108, 584),
        "기존 구글시트(25개 탭 · 수동 6단계)는 입력·월마감·수당 정산까지\n기능이 분산되어 현장 사용이 무거웠습니다.\n실무 체감이 가장 큰 핵심 KPI 2가지에만 집중해 재설계했습니다.",
        f_body,
        SLATE_BODY,
        WIDTH - 216,
        39,
    )

    # KPI 1 & KPI 2 side-by-side cards
    col_w = 452
    # KPI 1
    draw_round_card(draw, (72, 774, 72 + col_w, 1218), fill=WHITE, outline=BLUE_BORDER, outline_width=3)
    draw_pill(draw, (106, 812), "TARGET KPI 01", load_font(20, bold=True), BLUE_LIGHT, BLUE, pad_x=14, pad_y=7)
    draw.text((106, 874), "환율 반영 · DM 발송 시간", font=f_kpi_lbl, fill=NAVY_DARK)
    draw.text((106, 926), "10분 -> 30초", font=f_kpi_num, fill=BLUE)
    draw.line((106, 1004, 72 + col_w - 34, 1004), fill=SLATE_BORDER, width=2)
    draw_wrapped(
        draw,
        (106, 1026),
        "단가 조회·복사·초안 작성·대기\n6단계 수동 작업을\n드롭다운 원클릭으로 단축",
        f_kpi_desc,
        SLATE_BODY,
        col_w - 68,
        36,
    )

    # KPI 2
    x2_l = WIDTH - 72 - col_w
    draw_round_card(draw, (x2_l, 774, WIDTH - 72, 1218), fill=WHITE, outline=EMERALD_BORDER, outline_width=3)
    draw_pill(draw, (x2_l + 34, 812), "TARGET KPI 02", load_font(20, bold=True), EMERALD_BG, EMERALD_TEXT, pad_x=14, pad_y=7)
    draw.text((x2_l + 34, 874), "오기입 · 오발송 오류율", font=f_kpi_lbl, fill=NAVY_DARK)
    draw.text((x2_l + 34, 926), "0.0% 달성", font=f_kpi_num, fill=EMERALD_TEXT)
    draw.line((x2_l + 34, 1004, WIDTH - 72 - 34, 1004), fill=SLATE_BORDER, width=2)
    draw_wrapped(
        draw,
        (x2_l + 34, 1026),
        "외화 단가 오기입과 미동의\n고객 오발송을 5중 가드레일로\n발송 전 원천 차단",
        f_kpi_desc,
        SLATE_BODY,
        col_w - 68,
        36,
    )

    out = OUT_DIR / "card_01_overview.png"
    img.save(out, format="PNG")
    return out


def build_card_2() -> Path:
    img, draw = create_base_canvas(2)
    f_h1 = load_font(44, bold=True)
    f_sub = load_font(25, bold=False)
    f_num = load_font(22, bold=True)
    f_title = load_font(27, bold=True)
    f_prob = load_font(22, bold=False)
    f_sol = load_font(23, bold=True)

    draw.text((72, 126), "현장 페인포인트 & 해결 방식", font=f_h1, fill=NAVY_DARK)
    draw.text((72, 186), "불편했던 4가지 병목을 이렇게 바꿨습니다", font=f_sub, fill=SLATE_MUTED)

    items = [
        (
            "01",
            "외화 품목 역마진 & 수동 환산",
            "기존: 환율 변동마다 수동 계산 · 옛 단가로 견적 시 마진 하락",
            "해결: 매일 09:00 KST 기준환율 자동 고정 & P03 단가·마진 방어 즉시 계산",
        ),
        (
            "02",
            "정보통신망법 오발송 리스크",
            "기존: 수신동의 · 2년 만료 · 6개월 거래예외 · 이메일 오타를 수동 확인",
            "해결: 5중 발송 가드레일 실시간 검증 (위반 시 발송 버튼 자동 잠금)",
        ),
        (
            "03",
            "DM 본문 & 공식 견적서 이중 작업",
            "기존: 단가표 복사·초안·승인·대기까지 시트 여러 탭 왕복",
            "해결: 공식 제안서 PDF(이익률·광고표기 제외) 분리 생성 + AI 문구 + 원클릭 발송",
        ),
        (
            "04",
            "DB 탐색 비효율 & 이동 중 사용 불편",
            "기존: 거래처 메모·세금계산서 미발행·입금 미확인을 탭마다 검색",
            "해결: Sales DB AI 챗봇 탑재 + 갤럭시·아이폰 플래그십 모바일 최적화",
        ),
    ]

    y = 252
    card_h = 224
    gap = 24
    for idx, title, prob, sol in items:
        draw_round_card(draw, (72, y, WIDTH - 72, y + card_h))
        # Left number badge
        draw.rounded_rectangle((104, y + 30, 162, y + 76), radius=12, fill=NAVY)
        tw = draw.textlength(idx, font=f_num)
        draw.text((133 - tw / 2, y + 39), idx, font=f_num, fill=WHITE)
        draw.text((182, y + 34), title, font=f_title, fill=NAVY_DARK)

        draw_wrapped(draw, (104, y + 96), prob, f_prob, SLATE_MUTED, WIDTH - 208, 32)
        draw_wrapped(draw, (104, y + 144), sol, f_sol, BLUE, WIDTH - 208, 34)
        y += card_h + gap

    out = OUT_DIR / "card_02_solution.png"
    img.save(out, format="PNG")
    return out


def build_card_3() -> Path:
    img, draw = create_base_canvas(3)
    f_h1 = load_font(44, bold=True)
    f_sub = load_font(25, bold=False)
    f_step = load_font(22, bold=True)
    f_title = load_font(26, bold=True)
    f_desc = load_font(23, bold=False)

    draw.text((72, 126), "3분 체험 가이드", font=f_h1, fill=NAVY_DARK)
    draw.text((72, 186), "접속 후 아래 순서대로 한 번씩 눌러보세요", font=f_sub, fill=SLATE_MUTED)

    steps = [
        (
            "STEP 1",
            "환율 자동 반영 & 역마진 방어 확인",
            "C02 다라유통 선택 -> 우측 상단 [환율·발송 설정]에서 '시연용 환율 시뮬레이션 ON (1,550원)' 켜고 P03 단가 변화 확인",
        ),
        (
            "STEP 2",
            "AI 맞춤 문구 · PDF · 원클릭 발송",
            "[AI 맞춤 문구 다듬기] -> [제안서 PDF 다운로드] 내용 확인 -> [원클릭 DM 발송] 클릭 후 [발송 이력] 탭 확인",
        ),
        (
            "STEP 3",
            "5중 가드레일 자동 차단 체험",
            "C07(미동의) · C08(동의 2년 경과) · C09(6개월 초과) · C10(이메일 오류) 선택 시 발송 버튼이 자동 잠기는지 확인",
        ),
        (
            "STEP 4",
            "Sales DB Copilot AI 챗봇 테스트",
            "우측 챗봇의 빠른 질문 4종 클릭 + 자유 질문('이 고객 최근 거래 알려줘') 및 업무 외 질문('오늘 날씨?') 차단 확인",
        ),
        (
            "STEP 5",
            "모바일(갤럭시 · 아이폰) 화면 점검",
            "스마트폰에서도 웹 링크를 열어 상단 카드, 표 가독성, 버튼 터치감과 줄바꿈이 깔끔한지 함께 체크해 주세요",
        ),
    ]

    y = 252
    card_h = 176
    gap = 20
    for step_lbl, title, desc in steps:
        draw_round_card(draw, (72, y, WIDTH - 72, y + card_h))
        pill_box = draw_pill(draw, (104, y + 26), step_lbl, f_step, BLUE_LIGHT, BLUE, BLUE_BORDER, pad_x=16, pad_y=6)
        draw.text((pill_box[2] + 18, y + 29), title, font=f_title, fill=NAVY_DARK)
        draw_wrapped(draw, (104, y + 86), desc, f_desc, SLATE_BODY, WIDTH - 208, 35)
        y += card_h + gap

    out = OUT_DIR / "card_03_guide.png"
    img.save(out, format="PNG")
    return out


def build_card_4() -> Path:
    img, draw = create_base_canvas(4)
    f_h1 = load_font(44, bold=True)
    f_sub = load_font(25, bold=False)
    f_tag = load_font(21, bold=True)
    f_title = load_font(27, bold=True)
    f_desc = load_font(23, bold=False)
    f_url_lbl = load_font(22, bold=True)
    f_url = load_font(23, bold=False)

    draw.text((72, 126), "이런 피드백 부탁드려요", font=f_h1, fill=NAVY_DARK)
    draw.text((72, 186), "작은 의견도 바로 반영해서 완성도를 높이겠습니다", font=f_sub, fill=SLATE_MUTED)

    checks = [
        (
            "CHECK 01",
            "화면 구성 & 문구 직관성",
            "대시보드에 불필요하거나 헷갈리는 항목이 있는지, 영업팀 입장에서 바로 이해되는 흐름인지 봐주세요.",
        ),
        (
            "CHECK 02",
            "공식 견적·제안서 PDF 완성도",
            "고객에게 전달되는 제안서 PDF의 디자인, 단가표 레이아웃, 거래 조건 문구 중 보완할 부분을 알려주세요.",
        ),
        (
            "CHECK 03",
            "발표 시연용 챗봇 질문 & 시나리오",
            "최종 발표 시연 때 챗봇이나 대시보드에서 추가로 보여주면 임팩트가 클 만한 질문을 추천해 주세요.",
        ),
    ]

    y = 256
    card_h = 200
    gap = 24
    for tag, title, desc in checks:
        draw_round_card(draw, (72, y, WIDTH - 72, y + card_h))
        p_box = draw_pill(draw, (104, y + 30), tag, f_tag, EMERALD_BG, EMERALD_TEXT, EMERALD_BORDER, pad_x=16, pad_y=6)
        draw.text((p_box[2] + 18, y + 33), title, font=f_title, fill=NAVY_DARK)
        draw_wrapped(draw, (104, y + 96), desc, f_desc, SLATE_BODY, WIDTH - 208, 36)
        y += card_h + gap

    # Bottom Link Box (Navy dark card — clean URLs, NO Gmail integration note)
    draw_round_card(draw, (72, 938, WIDTH - 72, 1222), fill=NAVY_DARK, outline=None, shadow=False)
    draw.text((108, 976), "테스트 접속 링크 (카톡 하단 링크로 바로 열기)", font=load_font(25, bold=True), fill=(147, 197, 253))
    draw.line((108, 1024, WIDTH - 108, 1024), fill=(51, 65, 85), width=2)

    draw.text((108, 1048), "WEB APP", font=f_url_lbl, fill=(96, 165, 250))
    draw.text((254, 1048), "https://salesdm-hqwh7enhnafkruvbukwvhb.streamlit.app/", font=f_url, fill=WHITE)

    draw.text((108, 1114), "GITHUB", font=f_url_lbl, fill=(96, 165, 250))
    draw.text((254, 1114), "https://github.com/kdy0702/Sales_DM", font=f_url, fill=WHITE)

    draw.text(
        (108, 1170),
        "편하게 의견 남겨주시면 바로 반영하겠습니다!",
        font=load_font(22, bold=False),
        fill=(203, 213, 225),
    )

    out = OUT_DIR / "card_04_feedback.png"
    img.save(out, format="PNG")
    return out


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    outputs = [build_card_1(), build_card_2(), build_card_3(), build_card_4()]
    for p in outputs:
        print(f"Generated: {p}")


if __name__ == "__main__":
    main()
