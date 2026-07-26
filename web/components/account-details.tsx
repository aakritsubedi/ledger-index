'use client'

import React from 'react'
import {
  Building2,
  CalendarDays,
  CircleDollarSign,
  Eye,
  EyeOff,
  Hash,
  Landmark,
  ReceiptText,
  UserRound,
} from 'lucide-react'

export interface BatchAccount {
  account_id: string
  name?: string | null
  account_number?: string | null
  bank_name?: string | null
  currency?: string | null
  statement_period?: { from?: string | null; to?: string | null }
  opening_balance?: string | number | null
  closing_balance?: string | number | null
  total_inflow?: string | number | null
  total_outflow?: string | number | null
  transaction_count?: number
  covered_weeks?: string[]
  source_documents?: string[]
  warnings?: string[]
}

export interface BatchResult {
  batch_id?: string
  total_accounts?: number
  covered_weeks?: string[]
  accounts?: BatchAccount[]
  warnings?: string[]
}

function displayDate(value?: string | null) {
  if (!value) return 'Unavailable'
  const date = new Date(`${value}T00:00:00`)
  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
}

function displayMoney(value: string | number | null | undefined, currency?: string | null) {
  if (value === null || value === undefined || value === '') return 'Unavailable'
  const numeric = Number(String(value).replace(/[^0-9.-]/g, ''))
  if (!Number.isFinite(numeric)) return String(value)
  if (currency && /^[A-Z]{3}$/.test(currency)) {
    return new Intl.NumberFormat(undefined, {
      style: 'currency',
      currency,
      maximumFractionDigits: 2,
    }).format(numeric)
  }
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(numeric)
}

function DetailRow({ icon: Icon, label, children }: {
  icon: typeof Hash
  label: string
  children: React.ReactNode
}) {
  return (
    <div className="grid grid-cols-[16px_88px_1fr] items-start gap-2 py-1.5">
      <Icon className="mt-0.5 size-3.5 text-muted-foreground/55" />
      <span className="text-[11px] text-muted-foreground">{label}</span>
      <span className="min-w-0 break-words text-right text-[11px] leading-4 text-foreground/80">{children}</span>
    </div>
  )
}

export function AccountDetails({ result }: { result?: BatchResult }) {
  const [hideAmounts, setHideAmounts] = React.useState(false)
  const accounts = result?.accounts || []

  if (!accounts.length) return null

  const amount = (value: string | number | null | undefined, currency?: string | null) => (
    <span className={hideAmounts ? 'select-none tracking-[0.12em]' : 'tabular-nums'}>
      {hideAmounts ? '••••••' : displayMoney(value, currency)}
    </span>
  )

  return (
    <aside className="hidden w-[292px] shrink-0 overflow-y-auto border-l border-border/80 bg-background/45 px-5 py-5 xl:block">
      <div className="flex items-center justify-between">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.13em] text-muted-foreground">Account details</p>
          <p className="mt-1 text-[11px] text-muted-foreground/70">{accounts.length} connected account{accounts.length === 1 ? '' : 's'}</p>
        </div>
        <button
          type="button"
          onClick={() => setHideAmounts(value => !value)}
          className="grid size-8 place-items-center rounded-full text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
          aria-label={hideAmounts ? 'Show amounts' : 'Hide amounts'}
          title={hideAmounts ? 'Show amounts' : 'Hide amounts'}
          aria-pressed={hideAmounts}
        >
          {hideAmounts ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
        </button>
      </div>

      <div className="mt-5 space-y-7">
        {accounts.map((account, index) => (
          <section key={account.account_id} className={index ? 'border-t border-border/70 pt-6' : ''}>
            <div className="flex items-center gap-2.5 pb-3">
              <Landmark className="size-4 text-foreground/65" />
              <div className="min-w-0">
                <h3 className="truncate text-[13px] font-medium text-foreground/90">{account.bank_name || `Account ${index + 1}`}</h3>
                <p className="mt-0.5 text-[10px] text-muted-foreground">{account.currency || 'Currency unavailable'} · {account.transaction_count ?? 0} transactions</p>
              </div>
            </div>

            <DetailRow icon={UserRound} label="Holder">{account.name || 'Unavailable'}</DetailRow>
            <DetailRow icon={Building2} label="Bank">{account.bank_name || 'Unavailable'}</DetailRow>
            <DetailRow icon={Hash} label="Number"><span className="font-mono">{account.account_number || 'Unavailable'}</span></DetailRow>
            <DetailRow icon={CalendarDays} label="Period">
              {displayDate(account.statement_period?.from)}<br />{displayDate(account.statement_period?.to)}
            </DetailRow>

            <div className="my-3 border-y border-border/60 py-2">
              <DetailRow icon={CircleDollarSign} label="Opening">{amount(account.opening_balance, account.currency)}</DetailRow>
              <DetailRow icon={CircleDollarSign} label="Closing">{amount(account.closing_balance, account.currency)}</DetailRow>
              <DetailRow icon={CircleDollarSign} label="Inflow">{amount(account.total_inflow, account.currency)}</DetailRow>
              <DetailRow icon={CircleDollarSign} label="Outflow">{amount(account.total_outflow, account.currency)}</DetailRow>
            </div>

            <DetailRow icon={ReceiptText} label="Coverage">
              {account.covered_weeks?.length || 0} weeks · {account.source_documents?.length || 0} files
            </DetailRow>
            {account.warnings?.map(warning => (
              <p key={warning} className="mt-3 text-[10px] leading-4 text-amber-800/80">{warning}</p>
            ))}
          </section>
        ))}
      </div>
    </aside>
  )
}
