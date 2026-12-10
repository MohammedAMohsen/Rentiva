const publishedAt = '2026-12-08T09:00:00Z'

const pages = [
  {
    slug: 'privacy',
    title: { ar: 'الخصوصية', en: 'Privacy' },
    body: {
      ar: 'هذه صفحة سياسة تجريبية للمعاينة المحلية. تُعرض سياسة الخصوصية المعتمدة عند نشرها في الموقع.',
      en: 'This sample policy is for the local preview. The approved privacy policy appears here once it is published.',
    },
    version: 1,
    published_at: publishedAt,
  },
]

const pickup = {
  pickup_address: 'Rentiva · Preview pickup desk',
  pickup_directions: null,
  contact_email: null,
}

export const previewCameraGuide = {
  ar: 'تأكد عند الاستلام من وجود العدسة والبطارية والشاحن وحقيبة النقل.',
  en: 'Check that the lens, battery, charger, and carry case are present when you pick up the camera.',
}

export function readPublicInfoFixture(pathname: string) {
  if (pathname === '/content/') {
    return { count: pages.length, next: null, previous: null, results: pages }
  }
  if (pathname === '/headquarters/') {
    return {
      ...pickup,
      version: 1,
      hours: {
        timezone: 'Asia/Gaza',
        workdays: [0, 1, 2, 3, 6],
        holidays: [],
        opens: '09:00:00',
        closes: '18:00:00',
        pickup_start: '09:00:00',
        pickup_end: '12:00:00',
        return_due: '16:00:00',
      },
      currency: { code: 'USD', exponent: 2 },
    }
  }
  if (pathname === '/guides/frame-c4/') {
    return {
      id: 1,
      slug: 'frame-c4',
      names: { ar: 'كاميرا سينمائية', en: 'Cinema camera' },
      description: {},
      guide: previewCameraGuide,
    }
  }
  if (pathname === '/policies/current/') {
    return {
      pickup,
      policy: {
        id: 1,
        published_at: publishedAt,
        terms: {
          ar: 'تُحسب أيام التأجير من يوم الاستلام حتى يوم الإرجاع، ويُعرض الضمان منفصلًا عن الأجرة. هذه شروط عينة للمعاينة المحلية.',
          en: 'Rental days include both pickup and return. The security deposit is shown separately. These sample terms are for the local preview.',
        },
      },
    }
  }
  return pages.find((page) => pathname === `/content/${page.slug}/`)
}
