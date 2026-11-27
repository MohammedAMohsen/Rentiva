# Reference NEED-001 entry at publication preflight

| NEED-001 | بطاقات الرئيسية/البحث/التصنيفات | تأكد من serializers أن القائمة كانت بلا صورة؛ أضيف الحقل وفق طلب المالك | GET /api/v1/catalog/ يعيد card_image: null أو {position, labels, url} من أول صورة READY لغرض catalog_image وفق position/pk | دون طلب تفاصيل لكل بطاقة؛ WebP ومسار النشر الحالي مع fallback للغياب وفشل التحميل | معتمد صراحة في تكليف المالك2026-11-27؛ لا حملات أو متغيرات | نُفذ؛ مراجعة مستقلة PASS،639 اختبارًا لكل وضعAxes،80 تحققًا لكل خادم و4 قياسات ناجحة؛ Git/CI قيد النشر؛ [التقرير](/home/mohammed/MyFiles/Projects/Django/Rentiva/docs/backend/reports/need-001.md) و[العقد](/home/mohammed/MyFiles/Projects/Django/Rentiva/docs/backend/FRONTEND-CONTRACT.md#catalog-card-image--need-001) | حاجة الصورة عولجت تقنيًا؛ انتظار اكتمال Git/CI للتسليم؛ لا اعتماد أو بدء تصميم تلقائي |

The source reference file is outside the product repository; only this authorized entry is mirrored here. NEED-002/003 remain unapproved.
