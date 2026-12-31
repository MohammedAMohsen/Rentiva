# سكربتات الـBackend

| الملف | ماذا يفعل |
|---|---|
| `run_local.sh` | يشغّل المشروع كاملاً. انظر [RUNNING.md](../../docs/backend/RUNNING.md) |
| `scenario_*.py` | فحوص شاملة بخدمات حقيقية مؤقتة (الجدول أدناه) |
| `scenario_harness.py` | البيئة المؤقتة المشتركة بينها |
| `verify_backend.py` | الفحص الكامل: الاختبارات وفحوص CI، ثم السيناريوهات كلها |
| `benchmark_backend.py` | أزمنة السيناريوهات مقابل أهداف الأداء، وفحص ثبات عدد الاستعلامات |
| `benchmark_settlements_and_avatars.py` | أزمنة إضافية لنشر المطالبات والصورة الشخصية |
| `measure_search.py` | جودة البحث وسرعته بعبارات كتبها من لم يرَ الكود. يقرأ قاعدة التطوير ولا يغيّرها |
| `preview_mail.py` | صفحة محلية فيها نموذج من كل رسالة باللغتين، من أحداث الاختبارات نفسها. لا يرسل شيئاً |
| `try_photo.py` | صفحة محلية تجرّب صورة من هاتفك: الأصلية وبلا خلفية متجاورتين. لا تحفظ شيئاً |
| `evaluate_slice12.py` | تقييم المساعد الحالي. تستبدله الخطة 02 |

## السيناريوهات

كل سيناريو ينشئ قاعدة وRedis وNginx وGunicorn وعامل Celery خاصة به، ويحذفها عند الانتهاء. لا يقرأ `backend/.env` إلا لبيانات الاتصال بـPostgreSQL، ولا يلمس `rentiva_dev`.

```bash
cd backend && .venv/bin/python scripts/scenario_topups.py --functional-only --output /tmp/topups/runtime.json
```

دون `--functional-only` يقيس الأزمنة أيضاً ويستغرق وقتاً أطول. `scenario_full_journey.py` يحتاج الخيار دائماً، ومعه `--through lifecycle` للرحلة كاملة.

**لماذا بقيت ولم تُنقل إلى الاختبارات العادية؟** الاختبارات العادية تنفّذ المهام داخل الطلب وبلا Redis أو Nginx. هذه تثبت ما لا تراه: عمل العامل الحقيقي، وحدود Nginx، والاستئناف بعد توقف Redis أو موت العامل، وأن أمثلة Postman تعمل كما هي.

### جدول النقل (2026-12-29)

شُغّل كل سكربت قبل التسمية وبعدها، فتطابقت أسماء الفحوص وعددها. المجموع 1457.

| الاسم القديم | الاسم الجديد | ما يفحصه | الفحوص |
|---|---|---|---|
| `verify_slice01` | `scenario_accounts` | التسجيل والتفعيل، ودعوة الفريق وسحب الصلاحية، والصورة الخاصة | 25 |
| `verify_slice02` | `scenario_catalog` | نشر الكتالوج وصوره، والبحث والمقارنة والحزم | 80 |
| `verify_slice03` | `scenario_cart_and_quote` | سلة الزائر ودمجها، والعرض، وحذف السلال المنتهية | 43 |
| `verify_slice04` | `scenario_topups` | التعبئة والمطابقة والتصحيح، والاعتماد أثناء توقف Redis | 67 |
| `verify_slice05` | `scenario_booking` | تأكيد الحجز من السلة والهاتف، وأثناء توقف Redis | 76 |
| `verify_slice06` | `scenario_booking_changes` | التعديل والإلغاء وعجز الشركة وعدم الحضور | 45 |
| `verify_slice07` | `scenario_handover` | التجهيز والاستلام والإرجاع الجزئي والفحص والتمديد | 64 |
| `verify_slice08` | `scenario_settlements` | المطالبات والاعتراض ونسخها | 65 |
| `verify_slice09` | `scenario_refunds_and_closure` | الاسترداد والنتيجة المجهولة وإغلاق الحساب | 153 |
| `verify_slice10` | `scenario_support` | المحادثات والإسناد والمرفقات والقراءة | 93 |
| `verify_slice11` | `scenario_notifications` | الإرسال والتذكير، والاستئناف بعد انقطاع أو موت العامل | 106 |
| `verify_slice12` | `scenario_assistant` | المساعد الوهمي وحدوده. تستبدله الخطة 02 | 113 |
| `verify_slice13` | `scenario_portals_and_reports` | لوحات العميل والفريق والتقارير والمحتوى العام | 97 |
| `verify_slice14` و`verify_slice14_lifecycle` | `scenario_full_journey` و`scenario_full_journey_closing` | رحلة عميل واحدة من التسجيل إلى الإغلاق | 430 |

ما حُذف:
- `manual_slice14.py`: كان يُبقي بيئة مؤقتة مفتوحة لتجربة Postman يدوياً. فحصاه (مؤقّت المطالبات ينبّه ولا يحصّل مالاً) موجودان في `scenario_full_journey_closing`. البديل `run_local.sh`، وعنوانه هو عنوان ملف بيئة Postman نفسه.
- `preview_storefront.sh` و`seed_storefront_preview.py` و`seed_finance_preview.py` و`assistant_preview_env.py`: أوضاع المعاينة القديمة. البديل `run_local.sh` و`manage.py prepare_demo`، وبيانات الشريحة 3.

مجلدات Postman ما زالت بأسماء `Slice NN` لأن السيناريوهات تبحث عنها بها. ترتيبها من عمل الشريحة 10.
