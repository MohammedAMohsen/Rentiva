# إعادة ضبط البيانات — 2026-12-29

حُذفت كل البيانات القديمة بموافقة المالك، وبدأ المشروع بقاعدة واحدة فارغة. هذه الصفحة تقول ما حُذف، وأين نسخته، وكيف تُستعاد.

## ما حُذف

| المكان | القواعد |
|---|---|
| الخادم الرئيسي، المنفذ 5432 | `rentiva_db`، و`test_rentiva_db`، و`test_rentiva_db_1` إلى `_4`، و`rentiva_restore_check` (مؤقتة لاختبار النسخ) |
| `backend/.storefront-preview` (أربعة خوادم معاينة، الإصدار 19) | `rentiva_storefront_preview`، و`rentiva_accounts_preview`، و`rentiva_finance_preview`، و`rentiva_bookings_preview` |

وحُذف مع المجلد ما فيه من ملفات خاصة، وملفات دخول تجريبية، ومفاتيح Django، وسجلات.

لم تُنسخ قواعد `test_`، لأن الاختبارات تنشئها من جديد.

## النسخ الاحتياطية

المكان: `~/MyFiles/Rentiva-backups/2026-12-29/`، خارج git، ولا يقرؤه إلا صاحب الحساب.

| الملف | الجداول | الصفوف |
|---|---|---|
| `databases/rentiva_db.dump` | 108 | 783 |
| `databases/rentiva_storefront_preview.dump` | 103 | 1697 |
| `databases/rentiva_accounts_preview.dump` | 108 | 4459 |
| `databases/rentiva_finance_preview.dump` | 105 | 1239 |
| `databases/rentiva_bookings_preview.dump` | 108 | 919 |
| `storefront-preview-files/` | — | 170 ملفاً |
| `backend.env` | — | ملف الإعدادات قبل التغيير، وفيه مفاتيح |

**كيف تحققنا:** استُعيدت كل نسخة في قاعدة `rentiva_restore_check`، ثم قورنت بصمة محتوى كل جدول بالأصل، فتطابقت الخمس. وقورنت الملفات بالأصل فتطابقت.

**مجلد `Rentiva-private-media`** المذكور في الخطة لم يكن موجوداً عند الحصر، و`rentiva_db` لم تسجّل أي ملف.

**نقص قديم سبق النسخ:** 22 ملفاً مسجلاً في قواعد المعاينة لم يكن موجوداً على القرص (4 في الحسابات، و15 في المالية، و3 في الحجوزات). لم يُبحث عن السبب.

## طريقة الاستعادة

استعد في قاعدة جديدة باسم مختلف، ولا تستعد فوق `rentiva_dev`.

`rentiva_db` أُخذت من الإصدار 18، فتُستعاد على الخادم الرئيسي:

```bash
/usr/lib/postgresql/18/bin/createdb -h 127.0.0.1 -U rentiva rentiva_old
```

```bash
/usr/lib/postgresql/18/bin/pg_restore -h 127.0.0.1 -U rentiva --no-owner --exit-on-error -d rentiva_old ~/MyFiles/Rentiva-backups/2026-12-29/databases/rentiva_db.dump
```

كلمة المرور هي `DB_PASSWORD` في `backend/.env`.

النسخة أقدم من الكود بخمسة ترحيلات. لتشغيل الكود الحالي عليها نفّذ `migrate` بعد ضبط `DB_NAME=rentiva_old`.

نسخ المعاينات أُخذت من الإصدار 19 واختُبرت عليه فقط. تحتاج خادماً بالإصدار 19 وأداة `/usr/lib/postgresql/19/bin/pg_restore`.

## الوضع الجديد

- **الحساب `rentiva`:** يملك قواعد Rentiva وحدها، ويستطيع إنشاء القواعد لأن الاختبارات تحتاج ذلك. ليس مديراً، وPostgreSQL يمنعه من حذف قاعدة لا يملكها.
- **القاعدة `rentiva_dev`:** قاعدة التطوير الوحيدة. الاختبارات تنشئ `test_rentiva_dev` وتحذفها.
- **Redis:** كل مفتاح يبدأ بـ`rentiva:`، وصف مهام Celery اسمه `rentiva`. لذلك لا يقرأ مشروع آخر على Redis نفسه مفاتيحنا، ولا يأخذ مهامنا.
- **تحذير:** لا تستدعِ `cache.clear()` على Redis مشترك. الدالة تنفّذ `FLUSHDB`، فتمسح قاعدة Redis كلها بما فيها مفاتيح المشاريع الأخرى، ولا تحترم البادئة. الاختبارات آمنة لأنها تستعمل ذاكرة محلية بدل Redis.
- **عند النشر:** المهام التي بقيت في الصف القديم `celery` لن يأخذها أحد بعد تغيير الاسم. فرّغ الصف القديم قبل التحديث.

مفاتيح Rentiva القديمة في Redis كانت بلا اسم يميزها، فتُركت ولم تُفحص، حتى لا يُمس مشروع آخر.

سكربت `backend/scripts/preview_storefront.sh` ما زال موجوداً، وتشغيله ينشئ مجلد المعاينة القديم من جديد. لا تشغّله. الشريحة 2 تستبدله.
