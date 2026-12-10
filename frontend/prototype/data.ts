import { CatalogError } from '../src/catalog/api'
import type { Bilingual, EquipmentDetail, Page, Sector } from '../src/catalog/api'
import camera from './imagery/camera.webp'
import drill from './imagery/drill.webp'
import speaker from './imagery/speaker.webp'
import tent from './imagery/tent.webp'
import light from './imagery/light.webp'
import saw from './imagery/saw.webp'
import { previewCameraGuide, readPublicInfoFixture } from './public-info'

const sectors: Omit<Sector, 'id'>[] = [
  { slug: 'photo', labels: { ar: 'التصوير والإنتاج', en: 'Photo & video' }, photo: camera },
  { slug: 'tools', labels: { ar: 'أدوات العمل', en: 'Tools & DIY' }, photo: drill },
  { slug: 'events', labels: { ar: 'الصوت والفعاليات', en: 'Sound & events' }, photo: speaker },
  { slug: 'outdoors', labels: { ar: 'الرحلات والتخييم', en: 'Outdoor gear' }, photo: tent },
]

type Example = {
  slug: string
  sku: string
  sector: string
  names: Bilingual
  description: Bilingual
  spec: Bilingual
  value: string
  daily: number
  deposit: number
  quantity: number
  photo: string
}

const examples: Example[] = [
  {
    slug: 'frame-c4', sku: 'Frame C4', sector: 'photo',
    names: { ar: 'كاميرا سينمائية', en: 'Cinema camera' },
    description: { ar: 'كاميرا صغيرة لفِرق التصوير التي تتنقل بين المواقع. تُستلم مع عدسة، وبطارية وشاحن، وحقيبة نقل.', en: 'A compact cinema camera for shoots that move between locations. Includes a lens, battery, charger, and carry case.' },
    spec: { ar: 'دقة التسجيل', en: 'Recording resolution' }, value: '4K', daily: 4200, deposit: 18000, quantity: 2, photo: camera,
  },
  {
    slug: 'forge-18', sku: 'Forge 18', sector: 'tools',
    names: { ar: 'مثقاب لاسلكي', en: 'Cordless drill' },
    description: { ar: 'مثقاب للأعمال الخفيفة في الخشب والمعدن، مع بطارية قابلة للشحن وحقيبة.', en: 'A cordless drill for light wood and metal work, with a rechargeable battery and carry case.' },
    spec: { ar: 'جهد البطارية', en: 'Battery voltage' }, value: '18 V', daily: 1200, deposit: 4500, quantity: 4, photo: drill,
  },
  {
    slug: 'field-pa10', sku: 'Field PA10', sector: 'events',
    names: { ar: 'سماعة فعاليات محمولة', en: 'Portable PA speaker' },
    description: { ar: 'سماعة متنقلة للقاءات والعروض الصغيرة، مع مدخل للميكروفون ومقبض للحمل.', en: 'A portable speaker for small events and presentations, with a microphone input and carry handle.' },
    spec: { ar: 'حجم السماعة', en: 'Driver size' }, value: '10 in', daily: 2400, deposit: 8500, quantity: 2, photo: speaker,
  },
  {
    slug: 'ridge-2', sku: 'Ridge 2', sector: 'outdoors',
    names: { ar: 'خيمة لشخصين', en: 'Two-person tent' },
    description: { ar: 'خيمة خفيفة بمدخل واسع، تُستلم مع الأعمدة والأوتاد وحقيبة النقل.', en: 'A lightweight dome tent with a wide opening, packed with poles, stakes, and its carry bag.' },
    spec: { ar: 'السعة', en: 'Capacity' }, value: '2', daily: 1500, deposit: 5500, quantity: 3, photo: tent,
  },
  {
    slug: 'beam-l60', sku: 'Beam L60', sector: 'photo',
    names: { ar: 'لوحة إضاءة للتصوير', en: 'LED studio panel' },
    description: { ar: 'لوحة إضاءة محمولة للمقابلات وتصوير المنتجات، مع تحكم في الشدة.', en: 'A dimmable LED panel for interviews and tabletop shoots.' },
    spec: { ar: 'القدرة', en: 'Power' }, value: '60 W', daily: 1800, deposit: 7000, quantity: 3, photo: light,
  },
  {
    slug: 'cutline-165', sku: 'Cutline 165', sector: 'tools',
    names: { ar: 'منشار دائري', en: 'Circular saw' },
    description: { ar: 'منشار دائري لألواح الخشب مع ضبط عمق القطع.', en: 'A circular saw for timber and sheet material with an adjustable cut depth.' },
    spec: { ar: 'قطر الشفرة', en: 'Blade diameter' }, value: '165 mm', daily: 1700, deposit: 6500, quantity: 1, photo: saw,
  },
]

const kits = [{
  slug: 'interview-kit',
  current_version: {
    version: 1,
    labels: { ar: 'حزمة تصوير مقابلة', en: 'Interview kit' },
    description: { ar: 'كاميرا ولوحة إضاءة لتصوير مقابلة.', en: 'A camera and a light for an interview shoot.' },
    components: examples.filter((example) => ['frame-c4', 'beam-l60'].includes(example.slug)).map((example) => ({
      model: example.slug, names: example.names, quantity: 1, essential: example.slug === 'frame-c4',
    })),
  },
}]

function pageOf<T>(items: T[]): Page<T> {
  return { results: items, count: items.length, next: null, previous: null }
}

function equipment(example: Example, params: URLSearchParams): EquipmentDetail {
  const requested = Number(params.get('quantity') ?? 1)
  const dated = params.has('start_date') && params.has('end_date')
  const image = { position: 1, labels: example.names, url: example.photo }
  return {
    slug: example.slug,
    sku: example.sku,
    names: example.names,
    sector: example.sector,
    category: example.sector,
    brand: 'prototype',
    price: { daily_minor: String(example.daily), deposit_minor: String(example.deposit), currency: 'USD', currency_exponent: 2 },
    card_image: image,
    images: [image],
    availability: dated ? (requested <= example.quantity ? 'available' : 'unavailable') : 'not_checked',
    verified_quantity: dated ? Math.min(requested, example.quantity) : null,
    availability_checked_at: null,
    description: example.description,
    guide: example.slug === 'frame-c4' ? previewCameraGuide : {},
    specifications: [{ definition: { key: 'specification', labels: example.spec, unit: '' }, value: example.value }],
    accessories: [],
  }
}

export function readPrototype(path: string) {
  const url = new URL(path, 'https://preview.invalid/')
  const params = url.searchParams
  const publicInfo = readPublicInfoFixture(url.pathname)
  if (publicInfo !== undefined) return publicInfo
  if (url.pathname === '/operating-status/') return { rentals_enabled: false }
  if (url.pathname === '/catalog/sectors/') return pageOf(sectors.map((sector, i) => ({ ...sector, id: i + 1 })))
  if (url.pathname === '/catalog/categories/') return pageOf(sectors.map((sector, i) => ({
    id: i + 1, sector: i + 1, slug: sector.slug, labels: sector.labels, parent: null,
  })).filter((sector) => !params.has('sector') || sector.slug === params.get('sector')))
  if (url.pathname === '/catalog/brands/') return pageOf([{ slug: 'prototype', labels: { ar: 'معدات المعاينة', en: 'Preview gear' } }])
  if (url.pathname === '/catalog/tags/') return pageOf([])
  if (url.pathname === '/catalog/specifications/') return pageOf([])
  if (url.pathname === '/catalog/compare/') {
    const slugs = params.get('models')?.split(',') ?? []
    if (slugs.length < 2 || slugs.length > 10 || new Set(slugs).size !== slugs.length) throw new CatalogError(400)
    return slugs.map((slug) => {
      const model = examples.find((example) => example.slug === slug)
      if (!model) throw new CatalogError(404)
      return equipment(model, params)
    })
  }
  if (url.pathname === '/catalog/packages/') return pageOf(kits)
  if (url.pathname.startsWith('/catalog/packages/')) {
    const kit = kits.find(({ slug }) => url.pathname === `/catalog/packages/${slug}/`)
    if (!kit) throw new CatalogError(404)
    return kit
  }
  if (url.pathname === '/catalog/') {
    const query = (params.get('q') ?? '').trim().toLowerCase()
    const sector = params.get('sector')
    const category = params.get('category')
    const brand = params.get('brand')
    const min = Number(params.get('price_min') ?? 0)
    const max = Number(params.get('price_max') ?? 2147483647)
    const ordering = params.get('ordering')
    const matches = examples.filter((item) => {
      const content = [item.sku, ...Object.values(item.names), ...Object.values(item.description)].join(' ').toLowerCase()
      return (!sector || sector === item.sector) && (!category || category === item.sector)
        && (!brand || brand === 'prototype') && !params.has('tag')
        && item.daily >= min && item.daily <= max
        && query.split(/\s+/).every((term) => content.includes(term))
    })
    if (ordering === 'price') matches.sort((a, b) => a.daily - b.daily)
    if (ordering === '-price') matches.sort((a, b) => b.daily - a.daily)
    const results = matches.map((item) => equipment(item, params))
    return pageOf(params.get('available_only') === 'true' ? results.filter((item) => item.availability === 'available') : results)
  }

  const example = examples.find((item) => url.pathname === `/catalog/${item.slug}/`)
  if (!example) throw new CatalogError(404)
  return equipment(example, params)
}
