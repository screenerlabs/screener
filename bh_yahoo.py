"""BessHawk: سياسة واحدة لكل طلبات Yahoo في الفحص (بايثون).

القاعدة نفسها اللي في bh-yahoo.js: لو المزوّد رفض الطلب بسبب الكرمب أو الكوكي أو الحد (401 / 429 /
Invalid Crumb)، بنجدد الكوكي والكرمب الأول وبعدين نعيد المحاولة — إعادة نفس الطلب بالكرمب المرفوض
مابتنجحش أبداً. أي ملف بايثون بيكلم Yahoo لازم يستورد من هنا، والاختبار test_one_yahoo_policy
بيفشل لو حد كتب retry أو تجديد كرمب خاص بيه في ملف تاني.
"""
import time

AUTH_MARKERS = ("RateLimit", "429", "Too Many", "Crumb", "crumb", "401", "Unauthorized", "Invalid Cookie")


def is_session_error(e):
    msg = str(e)
    return any(m in msg for m in AUTH_MARKERS)


def yf_new_session(log=print):
    """كوكي وكرمب جداد. yfinance بيحتفظ بالكرمب في سنجلتون وبيرجّعه زي ما هو،
    فإعادة المحاولة بنفس الكرمب المرفوض بترجع مرفوضة تاني."""
    try:
        from yfinance.data import YfData
        y = YfData()                      # metaclass SingletonMeta: نفس النسخة اللي yfinance بيستخدمها
        try:
            if getattr(y, "_session", None) is not None:
                y._session.cookies.clear()   # الكوكي القديم اللي الكرمب مربوط بيه
        except Exception:
            pass
        y._cookie = None
        y._crumb = None                   # المرة الجاية _get_crumb_basic بيجيب واحد جديد
        return True
    except Exception as e:
        log(f"  تحذير: مش قادر أجدد الكوكي/الكرمب — {e}")
        return False


def yf_retry(fn, tries=3, wait=25, what="", log=print, sleep=time.sleep, renew=None):
    """yfinance بيرجع 429 لما نضغط عليه. بنعيد المحاولة بهدوء بدل ما نسيب شموع فاضية.
    خطأ جلسة (كرمب/كوكي/حد) = تجديد الجلسة قبل المحاولة الجاية. نفس السلوك اللي كان في us_screener.py بالحرف."""
    renew = renew or (lambda: yf_new_session(log))
    last = None
    for k in range(tries):
        try:
            out = fn()
            if out is not None:
                return out
        except Exception as e:
            last = e
            msg = str(e)
            if is_session_error(e):
                ok = renew()
                log(f"    {what}: المزوّد رفض الطلب ({msg[:60]}) — "
                    + ("اتمسح الكرمب والكوكي، محاولة جديدة بكرمب جديد" if ok else "تعذر تجديد الكرمب")
                    + f" ({k + 1}/{tries})")
                sleep(wait * (k + 1))
            else:
                sleep(3)
        else:
            sleep(wait * (k + 1))
    if what:
        log(f"  {what}: فشل بعد {tries} محاولات — {last}")
    return None
