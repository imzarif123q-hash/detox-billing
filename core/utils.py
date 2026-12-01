from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CURRENCY_SYMBOL = "\u09f3"
DEFAULT_ACCENT = "#059669"

BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")

EN_ONES = [
    "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
    "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
    "Seventeen", "Eighteen", "Nineteen",
]
EN_TENS = [
    "", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty",
    "Ninety",
]

BN_NUMBERS = [
    "শূন্য", "এক", "দুই", "তিন", "চার", "পাঁচ", "ছয়", "সাত", "আট", "নয়",
    "দশ", "এগারো", "বারো", "তেরো", "চৌদ্দ", "পনেরো", "ষোলো", "সতেরো", "আঠারো", "উনিশ",
    "বিশ", "একুশ", "বাইশ", "তেইশ", "চব্বিশ", "পঁচিশ", "ছাব্বিশ", "সাতাশ", "আঠাশ", "ঊনত্রিশ",
    "ত্রিশ", "একত্রিশ", "বত্রিশ", "তেত্রিশ", "চৌত্রিশ", "পঁয়ত্রিশ", "ছত্রিশ", "সাঁইত্রিশ", "আটত্রিশ", "ঊনচল্লিশ",
    "চল্লিশ", "একচল্লিশ", "বিয়াল্লিশ", "তেতাল্লিশ", "চুয়াল্লিশ", "পঁয়তাল্লিশ", "ছেচল্লিশ", "সাতচল্লিশ", "আটচল্লিশ", "ঊনপঞ্চাশ",
    "পঞ্চাশ", "একান্ন", "বাহান্ন", "তিপ্পান্ন", "চুয়ান্ন", "পঞ্চান্ন", "ছাপ্পান্ন", "সাতান্ন", "আটান্ন", "ঊনষাট",
    "ষাট", "একষট্টি", "বাষট্টি", "তেষট্টি", "চৌষট্টি", "পঁয়ষট্টি", "ছেষট্টি", "সাতষট্টি", "আটষট্টি", "ঊনসত্তর",
    "সত্তর", "একাত্তর", "বাহাত্তর", "তিয়াত্তর", "চুয়াত্তর", "পঁচাত্তর", "ছিয়াত্তর", "সাতাত্তর", "আটাত্তর", "ঊনআশি",
    "আশি", "একাশি", "বিরাশি", "তিরাশি", "চুরাশি", "পঁচাশি", "ছিয়াশি", "সাতাশি", "আটাশি", "ঊননব্বই",
    "নব্বই", "একানব্বই", "বিরানব্বই", "তিরানব্বই", "চুরানব্বই", "পঁচানব্বই", "ছিয়ানব্বই", "সাতানব্বই", "আটানব্বই", "নিরানব্বই",
]


def to_decimal(value, default=Decimal("0")):
    if value is None or value == "":
        return default
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return default


def quantize_money(value):
    return to_decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def format_lakh(value, decimals=2):
    amount = to_decimal(value).quantize(
        Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP
    )
    negative = amount < 0
    integer, _, fraction = f"{abs(amount):f}".partition(".")
    if len(integer) > 3:
        head, tail = integer[:-3], integer[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        integer = ",".join(groups + [tail])
    result = integer + (f".{fraction}" if fraction else "")
    return f"-{result}" if negative else result


def format_bdt(value, decimals=2):
    text = format_lakh(value, decimals)
    if text.startswith("-"):
        return f"-{CURRENCY_SYMBOL}{text[1:]}"
    return f"{CURRENCY_SYMBOL}{text}"


def to_bangla_digits(value):
    return str(value).translate(BN_DIGITS)


def _en_below_100(n):
    if n < 20:
        return EN_ONES[n]
    tens, ones = divmod(n, 10)
    return EN_TENS[tens] + (f"-{EN_ONES[ones]}" if ones else "")


def _en_below_1000(n):
    hundreds, rest = divmod(n, 100)
    parts = []
    if hundreds:
        parts.append(f"{EN_ONES[hundreds]} Hundred")
    if rest:
        parts.append(_en_below_100(rest))
    return " ".join(parts)


def integer_to_words_en(n):
    if n == 0:
        return "Zero"
    crore, n = divmod(n, 10_000_000)
    lakh, n = divmod(n, 100_000)
    thousand, n = divmod(n, 1_000)
    parts = []
    if crore:
        parts.append(f"{integer_to_words_en(crore)} Crore")
    if lakh:
        parts.append(f"{_en_below_100(lakh)} Lakh")
    if thousand:
        parts.append(f"{_en_below_100(thousand)} Thousand")
    if n:
        parts.append(_en_below_1000(n))
    return " ".join(parts)


def integer_to_words_bn(n):
    if n == 0:
        return BN_NUMBERS[0]
    crore, n = divmod(n, 10_000_000)
    lakh, n = divmod(n, 100_000)
    thousand, n = divmod(n, 1_000)
    hundred, rest = divmod(n, 100)
    parts = []
    if crore:
        parts.append(f"{integer_to_words_bn(crore)} কোটি")
    if lakh:
        parts.append(f"{BN_NUMBERS[lakh]} লাখ")
    if thousand:
        parts.append(f"{BN_NUMBERS[thousand]} হাজার")
    if hundred:
        parts.append(f"{BN_NUMBERS[hundred]} শত")
    if rest:
        parts.append(BN_NUMBERS[rest])
    return " ".join(parts)


def taka_to_words(value, lang="en"):
    amount = quantize_money(value)
    negative = amount < 0
    whole, paisa = divmod(int(abs(amount) * 100), 100)

    if lang == "bn":
        parts = []
        if whole or not paisa:
            parts.append(f"{integer_to_words_bn(whole)} টাকা")
        if paisa:
            parts.append(f"{integer_to_words_bn(paisa)} পয়সা")
        text = " ".join(parts) + " মাত্র"
        return f"ঋণাত্মক {text}" if negative else text

    parts = []
    if whole or not paisa:
        parts.append(f"{integer_to_words_en(whole)} Taka")
    if paisa:
        parts.append(f"{integer_to_words_en(paisa)} Paisa")
    text = " and ".join(parts) + " Only"
    return f"Minus {text}" if negative else text


def _hex_to_rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))


def _rgb_to_hex(rgb):
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def _mix(rgb, other, ratio):
    return tuple(round(c * (1 - ratio) + o * ratio) for c, o in zip(rgb, other))


def accent_palette(hex_color):
    try:
        rgb = _hex_to_rgb(hex_color)
    except (ValueError, AttributeError):
        hex_color = DEFAULT_ACCENT
        rgb = _hex_to_rgb(hex_color)
    luminance = (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255
    return {
        "accent": hex_color.lower(),
        "accent_rgb": " ".join(str(c) for c in rgb),
        "accent_hover": _rgb_to_hex(_mix(rgb, (0, 0, 0), 0.15)),
        "accent_soft": _rgb_to_hex(_mix(rgb, (255, 255, 255), 0.92)),
        "accent_fg": "#ffffff" if luminance < 0.6 else "#0f172a",
    }


def client_ip(request):
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[0].strip() or None
    return request.META.get("REMOTE_ADDR") or None


def querystring_without_page(request):
    params = request.GET.copy()
    params.pop("page", None)
    return params.urlencode()
