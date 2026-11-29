"""Анализ содержимого QR-кода с подробными объяснениями.

Каждая проверка возвращает Check: статус, название и понятное пояснение,
почему это важно. Итог собирается в Result с оценкой риска 0-100.
"""
import ipaddress
import re
import urllib.request
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlparse

SHORTENERS = {
    "bit.ly", "tinyurl.com", "t.co", "goo.gl", "is.gd", "cutt.ly", "rb.gy",
    "ow.ly", "clck.ru", "vk.cc", "shorturl.at", "tiny.cc", "buff.ly", "qr.link",
}
RISKY_TLDS = {
    "zip", "mov", "xyz", "top", "click", "country", "gq", "tk", "ml", "cf",
    "ga", "work", "loan", "support", "rest", "icu", "cam", "monster",
}
KEYWORDS = [
    "login", "signin", "verify", "secure", "update", "bonus", "gift", "wallet",
    "confirm", "account", "password", "prize", "free", "giveaway", "refund",
    "вход", "подтвер", "бонус", "приз", "возврат",
]
BRANDS = {
    "sber": ("sberbank.ru", "sber.ru", "sberbank.com"),
    "tinkoff": ("tinkoff.ru", "tbank.ru"),
    "alfabank": ("alfabank.ru",),
    "vtb": ("vtb.ru",),
    "paypal": ("paypal.com",),
    "google": ("google.com", "google.pl", "google.ru"),
    "apple": ("apple.com",),
    "amazon": ("amazon.com", "amazon.pl", "amazon.de"),
    "allegro": ("allegro.pl",),
    "blik": ("blik.com",),
    "revolut": ("revolut.com",),
    "gosuslugi": ("gosuslugi.ru",),
    "mbank": ("mbank.pl",),
    "pkobp": ("pkobp.pl", "ipko.pl"),
}
PAYMENT_HOSTS = {"qr.nspk.ru", "sub.nspk.ru"}
DANGEROUS_EXT = (".apk", ".exe", ".msi", ".scr", ".bat", ".jar")

ORDER = {"danger": 0, "warn": 1, "info": 2, "ok": 3}

URL_RE = re.compile(
    r"(?:https?://|www\.)[^\s<>\"']+|"
    r"\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|ru|org|net|info|xyz|top|click|tk|ml|ga|cf|gq|biz|icu|"
    r"site|online|shop|live|me|io|cc|su|link|store|app|pw|pl)(?:/[^\s<>\"']*)?", re.I)

# (ключ, статус, баллы, заголовок, пояснение, слова-маркеры)
PHRASE_GROUPS = [
    ("pressure", "warn", 20, "Давление и спешка",
     "Мошенники торопят, чтобы вы не успели подумать и проверить. Банки и госорганы не требуют "
     "решить всё за несколько минут и не угрожают блокировкой по СМС.",
     ["срочно", "немедленно", "в течение 24", "последнее предупреждение", "только сегодня",
      "заблокирован", "блокировк", "последний шанс", "в ближайшее время", "не откладывайте",
      "ограничен", "восстановления доступа", "подтвердить данные", "подтвердить аккаунт",
      "проверьте уведомление", "подозрительной активности", "срочное уведомление"]),
    ("secret", "danger", 35, "Просят секретные данные",
     "Код из СМС, CVV, пароль и ПИН нужны только вам. Настоящий сотрудник банка никогда их не спрашивает: "
     "с этими данными мошенник сам снимает деньги.",
     ["код из смс", "код из sms", "cvv", "cvc", "пин-код", "пин код", "пароль", "паспорт",
      "одноразовый код", "кодовое слово", "данные карты"]),
    ("authority", "warn", 20, "Выдают себя за официальных лиц",
     "Частая схема: «служба безопасности банка», «следователь» или «налоговая». Если сообщение кажется "
     "важным, не отвечайте на него, а перезвоните сами по номеру с карты или с официального сайта.",
     ["служба безопасности", "сотрудник банка", "безопасный счет", "безопасный счёт", "налогов",
      "штраф", "полиция", "следователь", "центробанк", "центральный банк"]),
    ("money", "warn", 20, "Обещания выгоды или просьба заплатить вперёд",
     "Выигрыши, «гарантированный доход», страховки и комиссии вперёд почти всегда обман: настоящие "
     "призы и возвраты не требуют предоплаты.",
     ["предоплат", "комисси", "страховк", "выигрыш", "приз", "гарантированный доход",
      "быстрый заработок", "инвестиц", "возврат средств", "компенсаци"]),
]


def find_urls(text: str) -> list:
    out = []
    for m in URL_RE.finditer(text or ""):
        u = m.group(0).rstrip(".,;:!?)»”")
        if u and u not in out:
            out.append(u)
    return out


def _phrase_hits(low: str) -> list:
    return [(g, [w for w in g[5] if w in low]) for g in PHRASE_GROUPS if any(w in low for w in g[5])]


def _luhn(num: str) -> bool:
    s, alt = 0, False
    for ch in reversed(num):
        d = int(ch)
        if alt:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        s += d
        alt = not alt
    return s % 10 == 0


def _purpose_flags(b, text: str):
    hits = [w for g in PHRASE_GROUPS for w in g[5] if w in (text or "").lower()]
    if hits:
        b.warn(20, "Тревожные слова в назначении платежа",
               "В назначении встречаются слова: " + ", ".join(hits[:3]) + ". Такие формулировки часто "
               "сопровождают обман, поэтому уточните у получателя, за что именно вы платите.")


@dataclass
class Check:
    status: str  # ok | info | warn | danger
    title: str
    why: str


@dataclass
class Result:
    kind: str
    group: str  # link | payment | other
    raw: str
    score: int
    title: str
    summary: str = ""
    details: list = field(default_factory=list)
    checks: list = field(default_factory=list)
    advice: list = field(default_factory=list)
    url: str = ""

    @property
    def level(self) -> str:
        if self.score < 20:
            return "safe"
        if self.score < 50:
            return "warn"
        return "danger"


class Builder:
    def __init__(self):
        self.score = 0
        self.checks: list[Check] = []

    def ok(self, title, why):
        self.checks.append(Check("ok", title, why))

    def info(self, title, why, weight=0):
        self.score += weight
        self.checks.append(Check("info", title, why))

    def warn(self, weight, title, why):
        self.score += weight
        self.checks.append(Check("warn", title, why))

    def danger(self, weight, title, why):
        self.score += weight
        self.checks.append(Check("danger", title, why))

    def problems(self) -> int:
        return sum(1 for c in self.checks if c.status in ("warn", "danger"))


def _summary(level: str, noun: str, n: int) -> str:
    if level == "safe":
        return (f"Явных признаков мошенничества не найдено. Мы проверили {noun} по набору правил, "
                "но это не абсолютная гарантия: проверка не может знать намерения владельца.")
    if level == "warn":
        return (f"Найдено признаков, требующих внимания: {n}. Каждый из них по отдельности "
                "ещё не доказывает обман, но вместе они повод вести себя осторожнее.")
    return (f"Найдены серьёзные признаки мошенничества: {n}. Мы советуем не продолжать "
            f"и не доверять этому коду.")


def _advice(group: str, level: str) -> list:
    if group == "link":
        if level == "danger":
            return [
                "Не открывайте эту ссылку и не вводите на ней пароли, коды из SMS и данные карты.",
                "Если QR-код был на листовке, наклейке или в письме, не доверяйте ему: мошенники "
                "часто клеят свои коды поверх настоящих.",
                "Нужен конкретный сервис? Откройте его сайт или приложение вручную, набрав адрес сами.",
                "Если вы уже ввели данные, срочно смените пароль и позвоните в банк, чтобы заблокировать карту.",
            ]
        if level == "warn":
            return [
                "Открывайте ссылку, только если знаете, кто её разместил и зачем.",
                "Не вводите пароли и данные карты, пока не убедитесь, что адрес в браузере совпадает "
                "с адресом настоящего сайта.",
                "Если ссылка сокращённая, нажмите «Раскрыть ссылку» и проверьте итоговый адрес.",
            ]
        return [
            "Перед вводом паролей или данных карты ещё раз сверьте адрес в адресной строке браузера.",
            "Не вводите коды из SMS на сайтах, на которые вы попали случайно.",
        ]
    if group == "payment":
        if level == "danger":
            return [
                "Не совершайте этот платёж.",
                "Уточните реквизиты у получателя другим способом, например позвоните ему по известному номеру.",
                "Если код висит в общественном месте, сообщите об этом владельцу заведения.",
            ]
        return [
            "Перед оплатой сверьте получателя и сумму в приложении банка: данные должны совпасть.",
            "Если код висит в магазине, на парковке или в кафе, убедитесь, что он не наклеен поверх настоящего.",
            "Переводы по реквизитам сложно вернуть. При малейших сомнениях запросите реквизиты у получателя напрямую.",
        ]
    if group == "message":
        if level == "danger":
            return [
                "Не отвечайте на сообщение и не переходите по ссылкам из него.",
                "Никому не называйте коды из СМС, пароли и данные карты, даже «сотруднику банка».",
                "Если сообщение якобы от банка, позвоните ему по номеру на обратной стороне карты.",
                "Удалите сообщение и заблокируйте отправителя.",
            ]
        return [
            "Если сообщение кажется важным, свяжитесь с отправителем другим способом, например позвоните сами.",
            "Не переходите по ссылкам из неожиданных сообщений, лучше откройте сайт вручную.",
        ]
    return ["Если вы не ожидали этот код и не знаете, откуда он, не выполняйте никаких действий."]


def _finish(kind, group, raw, title, b: Builder, details, noun, url="", extra_advice=None) -> Result:
    b.checks.sort(key=lambda c: ORDER[c.status])
    res = Result(kind=kind, group=group, raw=raw, score=min(b.score, 100), title=title,
                 details=details, checks=b.checks, url=url)
    res.summary = _summary(res.level, noun, b.problems())
    res.advice = list(extra_advice or []) + _advice(group, res.level)
    return res


# ---------- ссылки ----------
def reg_domain(host: str) -> str:
    parts = host.split(".")
    if len(parts) >= 3 and parts[-2] in {"co", "com", "org", "net", "gov"} and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def analyze_url(raw: str) -> Result:
    url = raw.strip()
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    # Validate malformed URLs before accessing parsed properties (e.g. unmatched IPv6 brackets).
    try:
        p = urlparse(url)
        host = (p.hostname or "").lower()
        _ = p.port  # raises ValueError for malformed ports
    except ValueError as exc:
        raise ValueError("Адрес имеет некорректный формат. Проверьте ссылку и попробуйте снова.") from exc
    if p.scheme not in ("http", "https") or not host or any(ch.isspace() for ch in host):
        raise ValueError("Адрес имеет некорректный формат. Проверьте ссылку и попробуйте снова.")
    if host.startswith(".") or host.endswith(".") or ".." in host:
        raise ValueError("Адрес имеет некорректный формат. Проверьте ссылку и попробуйте снова.")
    b = Builder()

    if p.scheme == "http":
        b.warn(25, "Нет шифрования (HTTP)",
               "Всё, что вы вводите на таком сайте, передаётся открытым текстом: пароли и данные карты "
               "можно перехватить. Современные честные сервисы используют защищённый HTTPS.")
    else:
        b.ok("Защищённое соединение (HTTPS)",
             "Данные между вами и сайтом шифруются. Но значок замка говорит лишь о шифровании, "
             "а не о честности сайта: мошенники тоже получают сертификаты.")

    if _is_ip(host):
        b.danger(40, "Вместо названия сайта указан IP-адрес",
                 "Настоящие сервисы почти всегда используют понятное название. IP-адрес вместо него "
                 "часто встречается у временных фишинговых страниц, чтобы скрыть владельца.")
    else:
        b.ok("Адрес с понятным доменным именем", "Сайт указан названием, а не набором цифр.")

    if "xn--" in host or any(ord(c) > 127 for c in host):
        b.danger(35, "В домене символы, похожие на привычные",
                 "Адрес записан так, что буквы других алфавитов выглядят как знакомые латинские "
                 "(например, кириллическая «а» вместо латинской «a»). Так делают точные копии известных сайтов.")
    else:
        b.ok("Домен написан обычными символами", "Подмены букв похожими символами не обнаружено.")

    if "@" in p.netloc:
        b.danger(40, "В адресе есть символ @",
                 "Всё, что стоит перед @, браузер игнорирует и переходит на адрес после него. "
                 "Мошенники пишут там название знакомого сайта, чтобы вы поверили, что ссылка настоящая.")

    if host in SHORTENERS:
        b.warn(25, "Сокращённая ссылка",
               "Настоящий адрес скрыт за сервисом сокращения, и увидеть, куда вы попадёте, нельзя. "
               "Нажмите «Раскрыть ссылку», чтобы узнать конечный адрес.")
    else:
        b.ok("Ссылка не сокращена", "Адрес показывает, куда именно вы перейдёте.")

    tld = host.rsplit(".", 1)[-1] if "." in host else ""
    if tld in RISKY_TLDS:
        b.warn(20, f"Подозрительная доменная зона (.{tld})",
               "Эта зона дешёвая и популярна у массовых рассылок мошенников. Это не доказательство обмана: "
               "на ней бывают и честные сайты, но риск подделки выше.")
    else:
        b.ok("Обычная доменная зона", f"Зона .{tld or '?'} не входит в список часто злоупотребляемых.")

    struct, w = [], 0
    if host.count(".") >= 4:
        struct.append("слишком много поддоменов")
        w += 15
    if host.count("-") >= 3:
        struct.append("много дефисов в названии")
        w += 10
    if len(url) > 100:
        struct.append("очень длинная ссылка")
        w += 10
    if struct:
        b.warn(w, "Запутанная структура адреса",
               "Замечено: " + ", ".join(struct) + ". Нагромождение частей помогает спрятать настоящий домен "
               "в конце или в середине адреса.")
    else:
        b.ok("Адрес выглядит простым и читаемым", "Структура ссылки не вызывает подозрений.")

    hits = [k for k in KEYWORDS if k in (host + p.path).lower()]
    if hits:
        b.warn(min(25, 10 * len(hits)), "Слова-приманки в адресе",
               "В адресе встречаются слова: " + ", ".join(hits[:4]) + ". Мошенники используют их, "
               "чтобы создать ощущение срочности или выгоды.")
    else:
        b.ok("Слов-приманок не найдено", "В адресе нет слов вроде «бонус», «подтвердите» или «login».")

    brand_hit = None
    for key, doms in BRANDS.items():
        if key in host and not any(host == d or host.endswith("." + d) for d in doms):
            brand_hit = (key, doms)
            break
    if brand_hit:
        b.danger(40, f"Похоже на подделку под «{brand_hit[0]}»",
                 f"В адресе есть название компании, но домен ей не принадлежит. Настоящий сайт находится на "
                 f"{', '.join(brand_hit[1])}. Это классический приём фишинга.")
    else:
        b.ok("Нет имитации известных брендов",
             f"Адрес сравнён со списком из {len(BRANDS)} популярных банков и сервисов. "
             "Проверка не охватывает все компании мира.")

    if p.path.lower().endswith(DANGEROUS_EXT):
        b.danger(40, "Ссылка ведёт на загрузку программы",
                 "Файлы такого типа могут установить вредоносное приложение. Не скачивайте их "
                 "по ссылкам из QR-кодов и сообщений.")

    is_payment = host in PAYMENT_HOSTS
    if is_payment:
        b.info("Платёжная ссылка СБП (НСПК)",
               "Домен принадлежит Национальной системе платёжных карт, через которую работает Система "
               "быстрых платежей. Сам домен надёжный, но получателя платежа нужно проверить в приложении банка: "
               "мошенники могут создать собственный платёжный код.", weight=10)

    details = [("Домен", host or "не определён"), ("Основной домен", reg_domain(host) if host else "-"),
               ("Протокол", p.scheme.upper())]
    if p.path and p.path != "/":
        details.append(("Путь", p.path[:80]))
    if p.query:
        details.append(("Параметров", str(len(parse_qs(p.query)))))

    return _finish("ПЛАТЁЖ СБП" if is_payment else "ССЫЛКА",
                   "payment" if is_payment else "link", raw,
                   "Платёжная ссылка" if is_payment else "Веб-ссылка", b, details,
                   "платёж" if is_payment else "ссылку", url=url)


# ---------- платежи ----------
def ru_account_valid(acc: str, bic: str):
    """Проверка контрольного ключа расчётного счёта по БИК. None, если проверить нельзя."""
    if not (acc.isdigit() and len(acc) == 20 and bic.isdigit() and len(bic) == 9):
        return None
    prefix = "0" + bic[4:6] if acc.startswith("301") else bic[-3:]
    weights = [7, 1, 3] * 7 + [7, 1]
    s = prefix + acc
    return sum(int(d) * k % 10 for d, k in zip(s, weights)) % 10 == 0


def iban_valid(iban: str) -> bool:
    iban = iban.replace(" ", "").upper()
    if not re.match(r"^[A-Z]{2}\d{2}[A-Z0-9]{8,30}$", iban):
        return False
    s = iban[4:] + iban[:4]
    num = "".join(str(int(ch, 36)) for ch in s)
    return int(num) % 97 == 1


def analyze_st00012(raw: str) -> Result:
    d = {}
    for part in raw.split("|")[1:]:
        if "=" in part:
            k, v = part.split("=", 1)
            d[k.strip()] = v.strip()
    b = Builder()
    name, acc, bic = d.get("Name", ""), d.get("PersonalAcc", ""), d.get("BIC", "")

    if name:
        b.ok("Получатель указан", f"В коде записано: «{name}». Убедитесь, что это именно тот, кому вы хотите платить.")
    else:
        b.danger(25, "Не указан получатель",
                 "В настоящих платёжных квитанциях всегда есть наименование получателя. Без него нельзя "
                 "понять, кому уйдут деньги.")

    if not acc:
        b.danger(30, "Не указан номер счёта", "Без номера счёта получателя платёж не может быть корректным.")
    elif not (acc.isdigit() and len(acc) == 20):
        b.warn(25, "Номер счёта в неверном формате",
               "Российский счёт состоит ровно из 20 цифр. Отличие может быть опечаткой или признаком подделки.")
    else:
        b.ok("Номер счёта в верном формате", "Счёт состоит из 20 цифр, как и положено.")

    if not bic:
        b.warn(15, "Не указан БИК банка", "По БИК определяется банк получателя. Без него платёж проверить сложнее.")
    elif not (bic.isdigit() and len(bic) == 9 and bic.startswith("04")):
        b.warn(15, "БИК в неверном формате", "Российский БИК состоит из 9 цифр и начинается с «04».")
    else:
        b.ok("БИК в верном формате", "Формат банковского идентификационного кода корректный.")

    valid = ru_account_valid(acc, bic)
    if valid is True:
        b.ok("Контрольный ключ счёта совпадает с БИК",
             "Номер счёта математически согласуется с банком, указанным в БИК. Подделка реквизитов "
             "наугад обычно эту проверку не проходит.")
    elif valid is False:
        b.warn(30, "Контрольный ключ счёта не совпадает с БИК",
               "Номер счёта не согласуется с банком по контрольной сумме. Возможны опечатка в реквизитах "
               "или намеренная подделка. Уточните реквизиты у получателя.")

    inn = d.get("PayeeINN", "")
    if inn:
        if inn.isdigit() and len(inn) in (10, 12):
            b.ok("ИНН в верном формате", "У организаций ИНН состоит из 10 цифр, у предпринимателей и людей из 12.")
        else:
            b.warn(10, "ИНН в неверном формате", "ИНН должен содержать 10 или 12 цифр.")

    _purpose_flags(b, d.get("Purpose", ""))

    names = {"Name": "Получатель", "PersonalAcc": "Счёт", "BankName": "Банк", "BIC": "БИК",
             "CorrespAcc": "Корр. счёт", "PayeeINN": "ИНН", "Purpose": "Назначение"}
    details = [(n, d[k]) for k, n in names.items() if k in d]
    if "Sum" in d:
        try:
            rub = int(d["Sum"]) / 100
            text = f"{rub:,.2f} RUB".replace(",", " ")
            details.append(("Сумма", text))
            if rub >= 100000:
                b.warn(10, "Крупная сумма платежа",
                       f"В коде указано {text}. Крупные платежи по QR-кодам — частая цель мошенников, "
                       "поэтому сверьте сумму особенно внимательно.")
            else:
                b.info("Сумма задана в коде", f"К оплате: {text}. Сверьте её со своим счётом или договором.")
        except ValueError:
            b.warn(15, "Сумма в неверном формате", "Сумма должна быть целым числом копеек.")
    else:
        b.info("Сумма не указана", "Вы вводите её сами. Это нормально для пожертвований и произвольных платежей.")
    return _finish("ПЛАТЁЖ", "payment", raw, "Платёжная квитанция (ST00012)", b, details, "платёж")


def analyze_upi(raw: str) -> Result:
    q = {k: v[0] for k, v in parse_qs(urlparse(raw).query).items()}
    b = Builder()
    pa = q.get("pa", "")
    if re.match(r"^[\w.\-]{2,256}@[a-zA-Z]{2,64}$", pa):
        b.ok("Адрес UPI в верном формате", f"Получатель: {pa}.")
    else:
        b.danger(30, "Адрес UPI отсутствует или неверен", "Без корректного адреса получателя платёж нельзя доверять.")
    if q.get("pn"):
        b.ok("Имя получателя указано", f"В коде: «{q['pn']}». Сверьте его при подтверждении платежа.")
    else:
        b.warn(10, "Имя получателя не указано", "Приложение банка не сможет показать, кому вы платите.")
    if q.get("am"):
        b.info("Сумма задана в коде", f"К оплате: {q['am']} {q.get('cu', '')}. Проверьте перед подтверждением.")
    names = {"pa": "Адрес UPI", "pn": "Получатель", "am": "Сумма", "cu": "Валюта", "tn": "Комментарий"}
    return _finish("ПЛАТЁЖ", "payment", raw, "Платёж UPI", b,
                   [(n, q[k]) for k, n in names.items() if k in q], "платёж")


def analyze_epc(raw: str) -> Result:
    L = raw.split("\n") + [""] * 12
    b = Builder()
    if L[5]:
        b.ok("Получатель указан", f"В коде записано: «{L[5]}».")
    else:
        b.danger(25, "Не указан получатель", "Без имени получателя нельзя понять, кому уйдут деньги.")
    if L[6] and iban_valid(L[6]):
        b.ok("IBAN корректен", "Номер счёта прошёл математическую проверку (контрольные цифры совпали).")
    elif L[6]:
        b.danger(30, "IBAN не прошёл проверку",
                 "Контрольные цифры номера счёта не сходятся. Скорее всего, в нём опечатка или он подделан.")
    else:
        b.danger(30, "Не указан IBAN", "Без номера счёта получателя платёж невозможен.")
    if L[7]:
        b.info("Сумма задана в коде", f"К оплате: {L[7]}. Проверьте её перед подтверждением.")
    _purpose_flags(b, L[10] or L[11])
    details = [("Получатель", L[5]), ("IBAN", L[6]), ("BIC", L[4]), ("Сумма", L[7]), ("Назначение", L[10] or L[11])]
    return _finish("ПЛАТЁЖ", "payment", raw, "Банковский перевод (SEPA)", b,
                   [(k, v) for k, v in details if v], "платёж")


def analyze_crypto(raw: str) -> Result:
    p = urlparse(raw)
    q = {k: v[0] for k, v in parse_qs(p.query).items()}
    addr = p.path or p.netloc
    b = Builder()
    if addr:
        b.ok("Адрес кошелька указан", "Сверьте его с адресом получателя символ за символом, лучше начало и конец.")
    else:
        b.danger(30, "Адрес кошелька не указан", "Без адреса получателя транзакцию отправить нельзя.")
    b.info("Криптотранзакции необратимы",
           "После отправки вернуть деньги невозможно: ни банк, ни поддержка сервиса этого не сделают. "
           "Подтверждайте перевод только если абсолютно уверены в получателе.", weight=10)
    details = [("Сеть", p.scheme.upper()), ("Адрес", addr)]
    if "amount" in q:
        details.append(("Сумма", q["amount"]))
    return _finish("ПЛАТЁЖ", "payment", raw, "Криптоплатёж", b, details, "платёж")


# ---------- прочее ----------
def analyze_wifi(raw: str) -> Result:
    f = dict(re.findall(r"([TSPH]):((?:\\;|[^;])*);", raw[5:]))
    t = f.get("T", "").upper()
    b = Builder()
    if t in ("", "NOPASS"):
        b.warn(30, "Открытая сеть без пароля",
               "Трафик в такой сети не шифруется, и другие подключённые устройства могут его перехватить. "
               "Не вводите в ней пароли и не открывайте банковские приложения.")
    elif t == "WEP":
        b.warn(25, "Устаревшая защита WEP", "Эта защита взламывается за минуты. Пользоваться такой сетью небезопасно.")
    else:
        b.ok(f"Сеть защищена ({t})", "Трафик шифруется паролем сети.")
    b.info("Код подключит устройство к сети",
           "После сканирования телефон может подключиться автоматически. Подключайтесь только к сетям, "
           "которые вам знакомы.")
    return _finish("WI-FI", "other", raw, "Подключение к Wi-Fi", b,
                   [("Сеть", f.get("S", "?")), ("Защита", t or "нет")], "сеть",
                   extra_advice=["Подключайтесь только если знаете, чья это сеть."])


def analyze_contact(raw: str) -> Result:
    b = Builder()
    b.info("Код запустит действие на телефоне",
           "Звонок, SMS или письмо. Мошенники используют такие коды, чтобы заставить вас отправить SMS "
           "на платный номер или позвонить по номеру, который выдаёт себя за банк.", weight=10)
    return _finish("КОНТАКТ", "other", raw, "Действие с контактом", b, [("Содержимое", raw)], "код")


def analyze_dangerous_scheme(raw: str) -> Result:
    b = Builder()
    b.danger(60, "Код содержит исполняемую команду",
             "Адреса такого типа не являются обычными сайтами и могут запускать код или открывать "
             "локальные файлы. Честные QR-коды их не используют.")
    return _finish("ОПАСНЫЙ КОД", "other", raw, "Подозрительный тип данных", b, [("Содержимое", raw[:120])], "код")


def analyze_message(raw: str) -> Result:
    """Текст СМС, письма или мессенджера: ссылки, давление, просьбы о секретных данных."""
    low = raw.lower()
    b = Builder()
    urls = find_urls(raw)
    for u in urls[:3]:
        sub = analyze_url(u)
        shown = u if len(u) < 38 else u[:35] + "…"
        if sub.score >= 20:
            names = "; ".join(c.title for c in sub.checks if c.status in ("warn", "danger"))
            b.warn(min(sub.score, 40), f"Подозрительная ссылка: {shown}",
                   f"Проверка адреса показала: {names}. Не переходите по ней, пока не убедитесь, что она настоящая.")
        else:
            b.ok(f"Ссылка {shown} выглядит нормально", "Явных признаков подделки в адресе нет, но "
                 "вводить пароли и данные карты всё равно стоит только на знакомых сайтах.")
    for (key, status, weight, title, why, _), words in _phrase_hits(low):
        text = why + " Замечено: " + ", ".join(words[:3]) + "."
        (b.danger if status == "danger" else b.warn)(weight, title, text)
    for m in re.finditer(r"(?:\d[ -]?){13,19}", raw):
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19:
            if _luhn(digits):
                b.info(f"Номер карты в тексте (…{digits[-4:]})",
                       "Номер корректный. Проверьте, чьё это имя в приложении банка, прежде чем переводить деньги.", 10)
            else:
                b.warn(15, f"Номер карты с ошибкой (…{digits[-4:]})",
                       "Контрольная цифра не сходится: это опечатка или подделка. Не переводите деньги по этому номеру.")
            break
    # For message analysis, detected warnings must not be hidden by the generic safe threshold.
    if b.problems() and b.score < 20:
        b.score = 20
    if not b.problems():
        b.ok("Тревожных фраз и подозрительных ссылок не найдено",
             "В тексте нет типичных приёмов мошенников. Это не гарантия, поэтому не сообщайте посторонним коды и пароли.")
    return _finish("СООБЩЕНИЕ", "message", raw, "Текст сообщения", b,
                   [("Ссылок найдено", str(len(urls))), ("Длина", f"{len(raw)} симв.")], "сообщение")


def analyze(text: str) -> Result:
    t = text.strip()
    low = t.lower()
    if low.startswith(("javascript:", "data:", "file:", "vbscript:")):
        return analyze_dangerous_scheme(t)
    if low.startswith(("http://", "https://")):
        return analyze_url(t)
    if t.startswith("ST0001"):
        return analyze_st00012(t)
    if low.startswith("upi://"):
        return analyze_upi(t)
    if t.startswith("BCD\n"):
        return analyze_epc(t)
    if low.startswith(("bitcoin:", "ethereum:", "litecoin:", "monero:")):
        return analyze_crypto(t)
    if low.startswith("wifi:"):
        return analyze_wifi(t)
    if low.startswith(("mailto:", "tel:", "sms:", "smsto:")):
        return analyze_contact(t)
    if re.match(r"^(www\.)?[a-z0-9-]+(\.[a-z0-9-]+)+(/\S*)?$", low):
        return analyze_url(t)
    if find_urls(t) or _phrase_hits(low) or len(t.split()) >= 6:
        return analyze_message(t)
    b = Builder()
    b.info("Обычный текст", "В коде нет ссылок, платёжных данных или команд. Это просто надпись.")
    return _finish("ТЕКСТ", "other", t, "Обычный текст", b, [("Длина", f"{len(t)} симв.")], "код")


def expand_url(url: str, timeout: int = 6) -> str:
    """Раскрывает редиректы. Возвращает конечный URL или пустую строку при ошибке."""
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "SAFEQR/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.geturl()
    except Exception:
        return ""
