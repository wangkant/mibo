"""A sum of money as a page, a shop or a button writes it, wherever that is."""
from __future__ import annotations

import re
import unicodedata

# Unicode's currency signs (general category Sc), as a regex class.
SIGNS = re.escape("".join(chr(c) for c in range(0x20, 0x10000) if unicodedata.category(chr(c)) == "Sc"))
SIGN = f"[{SIGNS}]"
# ISO 4217's codes of the money in use, without the three that are words of a page before a number (ALL, CUP, TOP).
_CODES = (
    r"AED|AFN|AMD|AOA|ARS|AUD|AWG|AZN|BAM|BBD|BDT|BGN|BHD|BIF|BMD|BND|BOB|BRL|BSD|BTN|BWP|BYN|BZD|CAD|CDF|CHF|CLP|CNY|COP|CRC|CVE|CZK|"
    r"DJF|DKK|DOP|DZD|EGP|ERN|ETB|EUR|FJD|FKP|GBP|GEL|GHS|GIP|GMD|GNF|GTQ|GYD|HKD|HNL|HTG|HUF|IDR|ILS|INR|IQD|IRR|ISK|JMD|JOD|JPY|KES|"
    r"KGS|KHR|KMF|KPW|KRW|KWD|KYD|KZT|LAK|LBP|LKR|LRD|LSL|LYD|MAD|MDL|MGA|MKD|MMK|MNT|MOP|MRU|MUR|MVR|MWK|MXN|MYR|MZN|NAD|NGN|NIO|NOK|"
    r"NPR|NZD|OMR|PAB|PEN|PGK|PHP|PKR|PLN|PYG|QAR|RMB|RON|RSD|RUB|RWF|SAR|SBD|SCR|SDG|SEK|SGD|SHP|SLE|SOS|SRD|SSP|STN|SVC|SYP|SZL|THB|"
    r"TJS|TMT|TND|TRY|TTD|TWD|TZS|UAH|UGX|USD|UYU|UZS|VES|VND|VUV|WST|XAF|XCD|XOF|XPF|YER|ZAR|ZMW|ZWG"
)
# What people write in place of a sign, before the number and after it.
_BEFORE = r"kr|Rs|Rp|RM|Fr"
_AFTER = r"kr|z\u0142|K\u010d|Ft|lei|TL|\u0440\u0443\u0431|\u0433\u0440\u043d|\u043b\u0432"
_NUMBER = r"(?:\d{1,3}(?:[ .,'\u2019\u00a0\u202f]\d{3})+(?:[.,]\d{1,2})?|\d[\d.,']*)"
# The currencies as words, where the word means hardly anything else beside a number.
_WORDS = (
    r"euros?|dollars?|d[o\u00f3]lar(?:es)?|yuan|yen|rupees?|pesos?|reais|francs?|francos?|Franken|roubles?|rubles?|rublos?|Rubel|"
    r"\u0435\u0432\u0440\u043e|\u0434\u043e\u043b\u043b\u0430\u0440\w*|\u0440\u0443\u0431\u043b\w*"
)
_CJK_WORDS = (
    r"[\u7f8e\u6b27\u6b50\u6e2f\u65e5\u52a0\u6fb3\u97e9\u97d3]\u5143|\u82f1[\u9551\u938a]|\u30e6\u30fc\u30ed|\u30c9\u30eb|\u30dd\u30f3\u30c9|"
    r"\uc720\ub85c|\ub2ec\ub7ec|\ud30c\uc6b4\ub4dc"
)
# A larger unit a number is counted in, written after it.
_UNITS = r"[\u5343\u4e07\u842c\u4ebf\u5104\ucc9c\ub9cc\uc5b5]{1,2}|(?:thousand|millions?|billions?|lakh|crore|mln|bn|[kKmM]|\u0442\u044b\u0441|\u043c\u043b\u043d|\u043c\u043b\u0440\u0434)(?!\w)\.?"
SUM = re.compile(rf"(?:{SIGN}|\b(?:{_CODES})|\b(?:{_BEFORE})\.?)\s?\d[\d.,'\u2019\u00a0\u202f ]*(?:\s?(?:{_UNITS}))?|"
                 rf"{_NUMBER}\s?(?:(?:{_UNITS})\s?)?(?:{SIGN}|{_CJK_WORDS}|[\u5143\u5186\u5713\u5706\uc6d0\u5757]|(?:{_CODES}|{_AFTER}|(?i:{_WORDS}))(?!\w))")
