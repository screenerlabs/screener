"""الخبر المؤثر: حدث من الشركة نفسها بيغيّر قيمتها. ده بس اللي بياخد نقطة الخبر في مود Day Trade.

  - المصدر: إفصاح رسمي (8-K)، أو بيان الشركة على وكالات البيانات. كلام الصحف والمحللين وقوايم الأسهم الطالعة بيتعرض ومش بيتحسب.
  - الأنواع: نتايج أعمال، رفع التوقعات، عقد مبلغه مكتوب بالمليون أو أكتر، استحواذ أو اندماج، موافقة هيئة الدواء، تجربة دوا ناجحة.
  - شركة بتتباع (استحواذ عليها) ما بتاخدش نقطة: سعرها بيقف عند سعر الصفقة.
  - نوع مش واضح = مش مؤثر، من غير تخمين.
"""
import re

from news_feed import names_it

WIRE = re.compile(r"business ?wire|globe ?newswire|pr ?newswire|access ?(news)?wire|newsfile|cision|\beqs\b", re.I)
TAIL = re.compile(r"\s+-\s+([^-]{3,30})$")          # "… - Business Wire" في مصادر بتجمع من الوكالات
AMOUNT = re.compile(r"(?:\$|€|£|USD|EUR|GBP)\s?[\d.,]+\s*(?:million|billion|[MB]n?)\b", re.I)
# مواعيد ومؤتمرات ودراسات سوق وإعلانات مكاتب محاماة ونوايا لسه ما حصلتش وطرح أسهم: مش حدث مؤثر حتى لو فيها كلمة من الأنواع
NOISE = re.compile(r"\bto (?:present|participate|host|report|release|announce|attend|showcase|highlight|discuss|webcast|hold)\b|\b(?:sets|schedules?|announces? date)\b|conference|webcast|earnings call|results call|calendar"
                   r"|market (?:size|share|report|forecast)|forecast to|profiling|\bstudy\b|industry report|strategic business report|investor (?:alert|notice)|shareholder (?:alert|notice)|securities alert|class action|law (?:firm|offices)|deadline"
                   r"|investigat|lawsuit|letters? of intent|\bLOI\b|memorandum|\bMOU\b|non-binding|offering|private placement|reverse (?:stock )?split|share consolidation|at-the-market|loan|credit (?:facility|agreement)|notes\b"
                   r"|general meeting|annual meeting|termination of|terminat(?:es|ed)\b|withdraw|postpone|delay|\bCEO\b.*\b(?:acquires|adds|buys)|(?:discussions?|minutes|comment letter|pathway|submits|submission|files for)\b", re.I)
KINDS = (
    ("merger", re.compile(r"\bto (?:be )?acquired?\b|\bacquires\b|\bagree\w* to (?:acquire|be acquired|merge)|\b(?:completes?|closes?|announces?|signs?)\b.{0,40}\b(?:acquisition|merger)\b|\bmerger agreement\b|\btender offer\b", re.I)),
    ("fda", re.compile(r"\b(?:FDA|EMA|European Commission)\b.{0,60}\b(?:approv(?:es|al|ed)|clear(?:s|ance|ed)|breakthrough|fast track)\b|\b(?:approval|clearance)\b.{0,20}\bfrom\b.{0,10}\bFDA\b", re.I)),
    ("trial", re.compile(r"(?=.*\b(?:phase [1-4]|topline|top-line|trial|clinical|pivotal)\b)(?=.*\b(?:positive|met (?:its |the |all )?(?:primary|co-primary)|statistically significant|meets (?:its |the )?primary)\b)", re.I)),
    ("guidance", re.compile(r"\b(?:raises?|increases?|lifts?|boosts?|hikes?)\b.{0,50}\b(?:guidance|outlook|forecast)\b", re.I)),
    ("earnings", re.compile(r"\b(?:reports?|announces?|delivers?|posts?|achieves?)\b(?=.*\b(?:quarter|half|fiscal|full[- ]year|Q[1-4]|year|nine months|six months)\b).*\b(?:results|earnings|revenues?)\b", re.I)),
    ("contract", re.compile(r"\b(?:contract|order|award(?:ed)?|agreements?(?! to sell)|deal)\b", re.I)),
)
# خبر أداء وحش من أي مصدر بيلغي النقطة: نتايج تحت المتوقع، أو تخفيض توقعات، أو رفض أو فشل
BAD = re.compile(r"\bmiss(?:es|ed)\b|below (?:estimates|expectations|consensus)|falls? short|\b(?:cuts?|lowers?|slash(?:es)?|reduces?|withdraws?)\b.{0,40}\b(?:guidance|outlook|forecast)\b|weak (?:guidance|outlook|forecast)"
                 r"|(?:fails?|failed|did not) (?:to )?meet|fails? .{0,30}(?:trial|study|endpoint)|complete response letter|clinical hold|\b(?:fraud|going concern|recalls?|short report|data breach)\b|(?:FDA|EMA) (?:rejects|declines)", re.I)


def release(x):
    """(العنوان من غير اسم الوكالة) لو الخبر بيان شركة، أو None."""
    h, src = x.get("headline") or "", x.get("source") or ""
    m = TAIL.search(h)
    if m and WIRE.search(m.group(1)):
        return h[:m.start()]
    return h if WIRE.search(src) else None


def of_headline(x):
    """نوع الحدث المؤثر في بيان الشركة، أو None."""
    h = release(x)
    if not h or NOISE.search(h) or BAD.search(h):
        return None
    k = next((k for k, r in KINDS if r.search(h)), None)
    return None if k == "contract" and not AMOUNT.search(h) else k


def of_filing(x):
    """نوع الحدث المؤثر في 8-K، أو None. اتفاق معاه دين أو أسهم جديدة = تمويل. 6-K و8.01 موضوعهم مش مكتوب في الفورم."""
    if str(x.get("form") or "").replace("/A", "") != "8-K" or str(x.get("form")).endswith("/A"):
        return None
    i = set(x.get("items") or [])
    return "earnings" if "2.02" in i else "merger" if "2.01" in i else "contract" if "1.01" in i and not i & {"2.03", "3.02"} else None


def target(h, t, name):
    """الشركة هي اللي بتتباع: سعرها بيقف عند سعر الصفقة، فمفيش حركة يوم فاضلة فيها."""
    m = re.search(r"\b(?:acquires?|acquired|acquisition of|takeover of|buyout of|to buy|buys)\s+(.+)", h, re.I)
    return bool(re.search(r"\b(?:be|being|been) (?:acquired|bought|taken private)\b", h, re.I) and names_it(h, t, name) or m and not m.group(0).lower().startswith("acquired by") and names_it(m.group(1), t, name))


def find(items, sec, t, name):
    """أول خبر مؤثر: {kind, headline, source, link, at} أو {kind, form, items, url, at}، أو None. البيان قبل الإفصاح لأنه بيقول الموضوع."""
    if any(BAD.search(x.get("headline") or "") or target(x.get("headline") or "", t, name) for x in items):
        return None
    for rows, of in ((items, of_headline), (sec, of_filing)):
        for x in rows:
            k = of(x)
            if k:
                return {**x, "kind": k}
    return None
