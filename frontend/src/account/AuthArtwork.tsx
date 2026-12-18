import { useEffect, useRef, useState } from 'react'
import { ArrowUpRight } from 'lucide-react'
import { Link } from 'react-router-dom'
import { usePreferences } from '../preferences'
import { accountCopy } from './copy'

const sceneInterval = 4000
const sceneLabels = { en: 'Equipment scenes', ar: 'مشاهد المعدّات' }
const scenes = [
  {
    name: 'cinema', image: 'account-camera',
    en: { title: 'Get the shot.', detail: 'Find a camera and the right support for your shoot.' },
    ar: { title: 'جهّز لقطتك القادمة.', detail: 'اختر الكاميرا وملحقات التثبيت التي تناسب تصويرك.' },
  },
  {
    name: 'lighting', image: 'account-scenes-night/lighting',
    en: { title: 'Shape the light.', detail: 'Set up lighting for the studio or on location.' },
    ar: { title: 'اضبط ضوء المشهد.', detail: 'جهّز إضاءة تناسب الاستوديو أو موقع التصوير.' },
  },
  {
    name: 'sound', image: 'account-scenes-night/sound',
    en: { title: 'Capture every detail.', detail: 'Find microphones and recording gear for clear sound.' },
    ar: { title: 'التقط كل تفصيل.', detail: 'اعثر على الميكروفونات ومعدّات تسجيل الصوت.' },
  },
  {
    name: 'outdoors', image: 'account-scenes-night/outdoors',
    en: { title: 'Pack for the outdoors.', detail: 'Pick shelter, lighting, and essentials for your trip.' },
    ar: { title: 'جهّز عدّتك للرحلة.', detail: 'اختر الخيمة والإضاءة ومستلزمات رحلتك.' },
  },
  {
    name: 'workshop', image: 'account-scenes-night/workshop',
    en: { title: 'Start with the right tool.', detail: 'Choose tools for the job you have on hand.' },
    ar: { title: 'ابدأ بالأداة المناسبة.', detail: 'اختر أدوات العمل التي يحتاجها مشروعك.' },
  },
  {
    name: 'events', image: 'account-scenes-night/events',
    en: { title: 'Get the stage ready.', detail: 'Find the lighting and sound gear for your event.' },
    ar: { title: 'جهّز منصّتك.', detail: 'اختر معدّات الإضاءة والصوت لفعاليتك.' },
  },
]

export default function AuthArtwork({ startingScene }: { startingScene: number }) {
  const { locale, stillBanner } = usePreferences()
  const images = useRef<(HTMLImageElement | null)[]>([])
  const [index, setIndex] = useState(startingScene)
  const [reducedMotion, setReducedMotion] = useState(() => matchMedia('(prefers-reduced-motion: reduce)').matches)
  const [hovered, setHovered] = useState(false)
  const [focused, setFocused] = useState(false)
  const canRotate = !reducedMotion && !stillBanner
  const nextIndex = (index + 1) % scenes.length
  const previousIndex = (index + scenes.length - 1) % scenes.length
  const visibleImages = canRotate ? [previousIndex, index, nextIndex] : [index]

  useEffect(() => {
    const motion = window.matchMedia('(prefers-reduced-motion: reduce)')
    function updateMotion(event: MediaQueryListEvent) {
      setReducedMotion(event.matches)
    }
    motion.addEventListener('change', updateMotion)
    return () => motion.removeEventListener('change', updateMotion)
  }, [])

  useEffect(() => {
    if (!canRotate || hovered || focused) return
    const timer = window.setInterval(() => {
      if (document.hidden) return
      const image = images.current[nextIndex]
      if (image?.complete && image.naturalWidth > 0) setIndex(nextIndex)
    }, sceneInterval)
    return () => window.clearInterval(timer)
  }, [canRotate, hovered, focused, nextIndex])

  return <aside className="auth-art" aria-label={sceneLabels[locale]}
    onPointerEnter={(event) => { if (event.pointerType === 'mouse') setHovered(true) }}
    onPointerLeave={() => setHovered(false)}
    onFocus={() => setFocused(true)}
    onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setFocused(false) }}>
    <div className="auth-art-media" aria-hidden="true">
      {scenes.map(({ name, image }, scene) => visibleImages.includes(scene) && <img key={name}
        ref={(image) => { images.current[scene] = image }}
        className={`auth-art-image auth-art-image-${name}${scene === index ? ' is-current' : ''}`}
        src={`/campaign/${image}-480.webp`}
        srcSet={`/campaign/${image}-480.webp 480w, /campaign/${image}-960.webp 960w`}
        sizes="(max-width: 760px) calc(100vw - 28px), 480px"
        fetchPriority={scene === startingScene ? 'high' : 'low'} decoding="async" alt="" />)}
    </div>
    <div className="auth-art-content">
      <div className="auth-art-copy">
        {scenes.map(({ name, [locale]: words }, scene) => <div key={name}
          className={scene === index ? 'is-current' : undefined} aria-hidden={scene !== index}>
          <p className="auth-art-title">{words.title}</p>
          <p className="auth-art-description">{words.detail}</p>
        </div>)}
      </div>
      <Link to="/equipment" className="auth-art-link">{accountCopy[locale].explore}<ArrowUpRight size={16} aria-hidden="true" /></Link>
    </div>
  </aside>
}
