import { useRead } from '../catalog/api'

export type HeadquartersData = {
  pickup_address: string | null
  pickup_directions: string | null
  contact_email: string | null
  currency: { code: string; exponent: number } | null
  hours: {
    timezone: string | null
    workdays: number[] | null
    holidays: string[] | null
    opens: string | null
    closes: string | null
    pickup_start: string | null
    pickup_end: string | null
    return_due: string | null
  }
}

export const useHeadquarters = (enabled = true) => useRead<HeadquartersData>('headquarters/', enabled)
