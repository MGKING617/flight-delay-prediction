"""Evaluate additional destinations against the archived departure records."""

from pathlib import Path

from lecture_helper import international_experiment as experiment

ADDITIONAL_DESTINATIONS = {
    "타오위안": ("TPE", "AS"), "홍콩": ("HKG", "AS"),
    "다낭": ("DAD", "AS"), "수안나폼(방콕)": ("BKK", "AS"),
    "깜라인(나트랑)": ("CXR", "AS"), "싱가포르": ("SIN", "AS"),
    "노이바이(하노이)": ("HAN", "AS"), "마닐라": ("MNL", "AS"),
    "떤 선녓(호찌민)": ("SGN", "AS"), "푸꾸옥": ("PQC", "AS"),
    "가오슝": ("KHH", "AS"), "세부": ("CEB", "AS"),
    "칭기즈칸(신 울란바토르) 국제공항": ("UBN", "AS"),
    "타이중": ("RMQ", "AS"), "마카오": ("MFM", "AS"),
    "쿠알라룸푸르": ("KUL", "AS"), "덴파사(응우라 라이)": ("DPS", "AS"),
    "클라크": ("CRK", "AS"), "치앙마이": ("CNX", "AS"),
    "자카르타(수카르노 하타)": ("CGK", "AS"), "팡라로": ("TAG", "AS"),
    "코타키나발루": ("BKI", "AS"), "프놈펜": ("PNH", "AS"),
    "푸껫": ("HKT", "AS"), "비엔티안": ("VTE", "AS"),
    "송산": ("TSA", "AS"), "칼리보": ("KLO", "AS"),
    "돈므앙(방콕)": ("DMK", "AS"), "마나도": ("MDC", "AS"),
    "양곤": ("RGN", "AS"), "카트비": ("HPH", "AS"),
    "시모지시마": ("SHI", "JP"), "이시가키": ("ISG", "JP"),
    "고마쓰": ("KMQ", "JP"), "요나고": ("YGJ", "JP"),
    "니가타": ("KIJ", "JP"), "나가사키": ("NGS", "JP"),
    "사가": ("HSG", "JP"), "아오모리": ("AOJ", "JP"),
    "미야자키": ("KMI", "JP"), "오카야마": ("OKJ", "JP"),
    "이바라키": ("IBR", "JP"), "도쿠시마": ("TKS", "JP"),
    "도야마": ("TOY", "JP"), "하코다테": ("HKD", "JP"),
    "석가장(스좌장)": ("SJW", "CN"), "계림": ("KWL", "CN"),
    "허페이": ("HFE", "CN"), "원저우": ("WNZ", "CN"),
    "양저우": ("YTY", "CN"), "옌청": ("YNZ", "CN"),
    "코펜하겐": ("CPH", "EU"), "취리히": ("ZRH", "EU"),
    "리스본": ("LIS", "EU"),
}


def main() -> None:
    experiment.DESTINATIONS.update(ADDITIONAL_DESTINATIONS)
    experiment.REGIONS = ("JP", "CN", "US", "EU", "AS")
    experiment.OUTPUT = Path("var/flight_delay/international_expanded_2026_v1")
    experiment.MODEL_VERSION = "outbound-expanded-through-2026-05-v1"
    experiment.run()


if __name__ == "__main__":
    main()
