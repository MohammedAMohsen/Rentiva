import { useQueryClient } from '@tanstack/react-query'
import { AccountField, fields } from '../account/forms'
import { useSession } from '../account/session'
import { StatusMessage } from '../feedback'
import { usePreferences } from '../preferences'
import { jsonBody } from '../requests'
import { staffFinancialRequest } from '../staff/verification'
import { useMoneyRead } from './api'
import type { TopupInstructions } from './api'
import { FormStatus, MoneyFrame, ReadState, SubmitButton, useFinancialAction, useMoneyCopy } from './ui'

const path = 'staff/topup-channel/'

export default function TopupChannelPage() {
  const t = useMoneyCopy()
  return <MoneyFrame title={t.channelSettings} intro={t.channelSettingsIntro} finance portalHeading className="rv-content">
    <TopupChannelSettings />
  </MoneyFrame>
}

function TopupChannelSettings() {
  const t = useMoneyCopy()
  const { locale } = usePreferences()
  const { version } = useSession()
  const queryClient = useQueryClient()
  const settings = useMoneyRead<TopupInstructions>(path, locale)
  const save = useFinancialAction()
  if (!settings.data) return <ReadState error={settings.error} retry={() => void settings.refetch()} />
  const { channel } = settings.data
  return <section className="money-card money-form-card" aria-label={t.channelSettings}>
    {import.meta.env.VITE_RENTIVA_FINANCE_PREVIEW && <StatusMessage tone="pending">{t.previewOnly}</StatusMessage>}
    {!channel && <p>{t.channelNotConfigured}</p>}
    <form key={channel?.id ?? 'initial'} className="account-form" onSubmit={(event) => {
      event.preventDefault()
      const values = fields(new FormData(event.currentTarget), 'institution', 'institution_name', 'receiving_account', 'beneficiary')
      void save.run('receiving-account', async () => {
        const result = await staffFinancialRequest<TopupInstructions>(path, locale, jsonBody('PUT', {
          ...values, expected_channel_id: channel?.id ?? null,
        }))
        queryClient.setQueryData(['money', version, path], result)
      }, { success: t.channelSaved })
    }}>
      <fieldset className="money-fieldset" disabled={save.pending}>
        <div className="account-fields-pair">
          <AccountField label={t.institution} name="institution_name" defaultValue={channel?.institution_name} required maxLength={100} />
          <AccountField label={t.beneficiary} name="beneficiary" defaultValue={channel?.beneficiary} required maxLength={120} />
          <AccountField label={t.account} name="receiving_account" dir="ltr" spellCheck={false} defaultValue={channel?.receiving_account}
            hint={t.receivingAccountHint} required maxLength={40} pattern="[a-z0-9][a-z0-9._\/\-]{0,39}" />
          <AccountField label={t.institutionCode} name="institution" dir="ltr" spellCheck={false} defaultValue={channel?.institution}
            hint={t.institutionCodeHint} required maxLength={40} pattern="[a-z0-9][a-z0-9\-]{0,39}" />
        </div>
        <dl className="money-facts"><div><dt>{t.currency}</dt><dd><bdi>USD</bdi></dd></div></dl>
        <SubmitButton pending={save.pending}>{t.saveChannel}</SubmitButton>
      </fieldset>
    </form>
    <FormStatus {...save.feedback} />
  </section>
}
