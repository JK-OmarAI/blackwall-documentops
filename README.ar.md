# BLACKWALL DocumentOps | مراجعة الفواتير والإيصالات

[English](README.md) · [فيديو التشغيل](docs/demo.mp4) · [الاختبارات](docs/verification.md) · [واجهة البرمجة والتكامل](docs/integration.md)

تطبيق محلي يحوّل صفحات المستندات إلى صور، ويقرأها بمحرك OCR يعمل على المعالج، ثم يعرض الحقول مع الصفحة الأصلية للمقارنة. كل عملية تصدير تتطلب اعتمادًا بشريًا. المشروع عرض تجريبي ببيانات اصطناعية فقط، ولا يحتاج إلى اشتراك مدفوع.

<picture>
  <source media="(max-width: 950px)" srcset="docs/mobile.png">
  <img src="docs/review.png" alt="شاشة مراجعة فاتورة بها فرق في الإجمالي">
</picture>

## التشغيل

ثبّت Docker Compose v2 وPython 3.11. شغّل الأمر الأول مرة واحدة من جذر المشروع لإنشاء مفتاحين عشوائيين داخل ملف `.env` محلي. لا ترفع الملف أو تشاركه.

```sh
python scripts/setup.py
docker compose up -d --build --wait api
```

1. افتح [واجهة المراجعة](http://127.0.0.1:8180) واستخدم قيمة `OPS_KEY` للدخول. خصّص `APPROVAL_KEY` للمراجع.
2. ارفع [فاتورة الشحن](examples/freight.png). الإجمالي المطبوع ١٨٦٠، بينما المجموع قبل الضريبة ١٧٠٠ والضريبة ١٥٠. ارفض الفاتورة واطلب تصحيح المصدر. صحّح فقط أخطاء القراءة التي تحققت منها بصريًا.
3. ارفع [فاتورة سليمة](examples/compute.pdf) أو [إيصالًا](examples/counter.jpg). قارن الحقول بالصورة، وافتح تفاصيل القراءة وسجل القرارات. بعد الموافقة نزّل Excel أو CSV أو JSON. رفع الملف نفسه يعيد السجل الموجود.
4. استخدم زر Lock عند الانتهاء. لإيقاف التطبيق مع حفظ البيانات شغّل `docker compose --profile automation down`. تجنب حذف وحدة التخزين. احتفظ بنسخة احتياطية متسقة مع SQLite قبل الترقية، وجرّب الاسترجاع في مجلد منفصل.

## الأتمتة والتكامل

شغّل `docker compose --profile automation up -d --build --wait` وافتح [n8n محليًا](http://localhost:8181). استورد [ملف التدفق](n8n/intake.json) واربط عقدة الاستقبال بمفتاح مستقل في `X-Webhook-Key` وعقدة المعالجة بمفتاح المشغل في `X-Ops-Key`. لا تضف مفتاح المراجع. فعّل التدفق في البيئة المعزولة فقط. أرسل محتوى الملف بصيغة Base64 داخل الحقل `content_b64` عبر POST إلى `/webhook/documentops-v1`. يمكن استخدام `/events` مباشرة على المنفذ 8180.

بعد اعتماد فاتورة، يمكن إعداد بياناتها لمدقّق Smart Invoice Audit. يضيف المراجع بيانات المورد وأمر الشراء والبنود والحساب من مصدر موثوق مستقل. الإرسال إلى نسخة محلية يتطلب تشغيلًا صريحًا. راجع [الخطوات والأمثلة](docs/integration.md). لا توجد مدفوعات أو اتصالات بنظام إنتاج.

## النطاق والقياس

الواجهة وتسميات الحقول المدعومة بالإنجليزية. يدعم التطبيق مستندًا واحدًا في كل ملف، حتى ٣ صفحات PDF أو صورة PNG أو JPEG، بحد أقصى ٥ ميبيبايت و١٢ مليون بكسل للصورة. العملات هي USD وEUR وGBP وCAD. أدخل التاريخ بصيغة YYYY-MM-DD والمبالغ بمنزلتين عشريتين. لا يشمل التقييم الخط اليدوي أو المستندات العربية.

من أصل ١٢ مستندًا اصطناعيًا منفصلًا عن أمثلة التطوير، طابق ٩٥ حقلًا من ٩٦، وطابق ١١ مستندًا بالكامل قبل أي تعديل بشري. أخفق في قراءة إجمالي [الإيصال الثاني](evaluation/heldout/case-02.jpg)، فأحاله للمراجعة. العينة صغيرة ولا تثبت دقة المستندات الحقيقية. لإعادة الاختبار استخدم بيئة Python معزولة من جذر المستودع.

```sh
python -m pip install --only-binary=:all: -r requirements-test.txt
python -m pytest -q
python -m evaluation.score
```

<picture>
  <source media="(max-width: 950px)" srcset="docs/visual-architecture/workflow-mobile.png">
  <img src="docs/visual-architecture/workflow-dark.png" alt="مراحل القراءة والتحقق والاعتماد">
</picture>

[مصدر الرسم](docs/visual-architecture/diagram.json) · [المعمارية](docs/visual-architecture/architecture.png) · [دليل الشيفرة](docs/visual-architecture/SOURCES.md)

### معمارية النظام

<picture>
  <source media="(max-width: 950px)" srcset="docs/visual-architecture/architecture-mobile.png">
  <img src="docs/visual-architecture/architecture.png" alt="توزيع مهام النظام">
</picture>

[صور الاعتماد والموبايل](docs/gallery.md)

يحتفظ التطبيق بصور الصفحات والنصوص والقرارات في قاعدة محلية غير مشفرة على مستوى التطبيق. لا تعرض المنافذ للإنترنت. قبل أي استخدام فعلي يلزم تحديد سياسات الحذف والتشفير والصلاحيات الفردية واختبار عينة ممثلة ومصرح بها.

## تدقيق الفاتورة بعد المراجعة

[الفيديو المحلي](docs/audit-demo.mp4) · [خطوات التشغيل](docs/integration.md#smart-invoice-audit) · [نتائج الاختبار](docs/verification.md#paired-review-trial)

استخدم `examples/auditable.pdf` مع بيانات المورد المطابقة. الاعتماد يسمح بتصدير الحقول التي راجعها الموظف، وقرار التدقيق المحاسبي مستقل. نفّذ `python scripts/audit_demo.py --audit-root ../smart-invoice-audit-pipeline` مع النسخة المراجعة الموثوقة من المشروع الثاني. الاختبار محلي بمفاتيح مؤقتة. يحاكي موافقة المراجع ويتحقق من تصدير ثلاثة تنسيقات. سجّل فاتورة اصطناعية بقيمة 1,850 دولارًا مرة واحدة رغم إعادة الإرسال، ورفض اختلاف المورد وتغيير تاريخ الاستحقاق. لا توجد مدفوعات.

<picture>
  <source media="(max-width: 950px)" srcset="docs/visual-architecture/handoff-mobile.png">
  <img src="docs/visual-architecture/handoff.png" alt="مسار المراجعة والتصدير والتدقيق">
</picture>

[الرسم القابل للتحرير](docs/visual-architecture/handoff.svg)
