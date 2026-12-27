import { CalendarDays } from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import { useSession, assertSessionVersion } from '../account/session'
import { DateSpan } from '../catalog/ui'
import ConfirmationDialog from '../ConfirmationDialog'
import { StatusMessage } from '../feedback'
import { usePreferences } from '../preferences'
import { moneyPost } from '../wallet/api'
import type { Booking, ChangePreview } from './api'
import { DifferenceAmounts, RemovedDays, effectiveGrace } from './ChangeAmounts'
import { BookingFetch, BookingTime, Recovery, bookingError, useBookingAttempt, useBookingCopy, useExpired } from './ui'

export default function CancelBookingDialog({ booking, operation, onDismiss }: {
  booking: Booking; operation: ReturnType<typeof useBookingAttempt>; onDismiss: () => void
}) {
  const t = useBookingCopy()
  const { locale } = usePreferences()
  const { version } = useSession()
  const { booking_id, revision, agreement } = booking
  const preview = useQuery({
    queryKey: ['booking-cancellation', version, booking_id, revision, locale],
    queryFn: async () => {
      assertSessionVersion(version)
      const result = await moneyPost<ChangePreview>(`bookings/${booking_id}/preview/`, locale, {
        action: 'cancel', revision,
      })
      assertSessionVersion(version)
      return result
    },
    enabled: !operation.attempt,
    retry: false, gcTime: 0, staleTime: Infinity, refetchOnWindowFocus: false,
  })
  const graceEnd = effectiveGrace(agreement)
  const graceExpired = useExpired(graceEnd)
  const data = preview.data
  const expired = useExpired(data?.expires_at)
  const failed = preview.error ?? operation.error
  const stale = data && (data.action !== 'cancel' || data.difference.base_revision !== revision)
  const busy = preview.isFetching || operation.pending
  const ready = data && !stale && !failed && !expired && !busy && !operation.attempt && operation.ready

  function confirm() {
    if (!ready || Date.parse(data.expires_at) <= Date.now()) return
    void operation.run({
      key: crypto.randomUUID(), action: 'booking_change', booking_id, preview_id: data.preview_id,
    }, false)
  }

  return <ConfirmationDialog title={t.cancelFinal} description={t.cancelFinalIntro}
    confirm={ready ? t.confirmCancel : undefined} dismiss={operation.attempt ? t.close : t.keepBooking}
    busy={operation.pending} onConfirm={confirm} onDismiss={onDismiss}>
    {!operation.ready ? <BookingFetch read={operation.identity} /> : operation.attempt ? <Recovery operation={operation} /> : <>
      <div className="booking-cancel-period"><CalendarDays size={18} aria-hidden="true" /><DateSpan start={agreement.start_date} end={agreement.end_date} /></div>
      {preview.isFetching ? <StatusMessage tone="pending">{t.checkCancellation}</StatusMessage>
        : failed || expired || stale ? <div className="feedback-stack">
          <StatusMessage tone="error">{expired ? t.cancelExpired : stale ? t.conflict : bookingError(failed, t)}</StatusMessage>
          <button type="button" className="button button-secondary"
            onClick={() => { operation.reset(); void preview.refetch() }}>{t.retry}</button>
        </div>
          : data && <>
            <div className={data.difference.fee_minor === '0' ? 'booking-fee-note' : 'booking-fee-note booking-fee-warning'}>
              <strong>{data.difference.fee_minor === '0' ? t.fullyReturned : t.feeExplanation}</strong>
            </div>
            {data.difference.fee_minor === '0' && graceEnd && !graceExpired &&
              <p>{t.graceActive} <BookingTime seconds value={graceEnd} zone={agreement.timezone} /></p>}
            <DifferenceAmounts difference={data.difference} amend={false} />
            {data.difference.cancelled_days.length > 0 && <RemovedDays difference={data.difference} booking={booking} />}
            <p className="booking-cancel-expiry">{t.expires} <BookingTime value={data.expires_at} zone={agreement.timezone} /></p>
          </>}
    </>}
  </ConfirmationDialog>
}
