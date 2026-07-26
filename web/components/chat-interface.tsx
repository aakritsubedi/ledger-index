'use client'

import { useState, useRef, useLayoutEffect, useEffect } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { AccountDetails, type BatchResult } from '@/components/account-details'
import {
  AlertCircle,
  BrainCircuit,
  CalendarClock,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  CircleDashed,
  Calculator,
  Database,
  Eraser,
  FileCheck2,
  FileInput,
  FileSearch,
  GitBranch,
  HardDrive,
  Loader2,
  Rows3,
  Save,
  Send,
  Sparkles,
} from 'lucide-react'

interface StepMetadata {
  title?: string
  stage?: string
  data?: unknown
  type?: string
  requestId?: string
  status?: 'running' | 'complete' | 'error'
}

interface Message {
  id: string
  role: 'user' | 'assistant'
  type?: 'answer' | 'step'
  content: string
  timestamp: Date
  stepMetadata?: StepMetadata
}

interface ChatInterfaceProps {
  batchId: string
  documentName: string
  status: 'uploading' | 'processing' | 'ready' | 'error'
  errorMessage?: string
  result?: BatchResult
  fileNames?: string[]
}

type RenderItem =
  | { kind: 'message'; message: Message }
  | { kind: 'activity'; id: string; steps: Message[] }

const STEP_TYPE_PATTERN = /step|status|progress|tool|search|retriev|analy|reason|query|source|context/
const COMPLETE_PATTERN = /complete|completed|done|success|finished|end/
const ERROR_PATTERN = /error|failed|failure/

const PDF_PROCESSING_STEPS = [
  {
    title: 'Saving PDF locally',
    detail: 'Writing the uploaded source file into the batch workspace.',
    icon: HardDrive,
  },
  {
    title: 'Saving batch entry',
    detail: 'Registering the batch and document record in the database.',
    icon: Database,
  },
  {
    title: 'Converting PDF to Markdown',
    detail: 'Creating a machine-readable representation of the statement.',
    icon: FileInput,
  },
  {
    title: 'Extracting statement metadata',
    detail: 'Using AI to identify the bank, account, period, balances, headers, mappings, header, and footer.',
    icon: BrainCircuit,
  },
  {
    title: 'Cleaning extracted Markdown',
    detail: 'Removing repeated table headers and known statement header and footer content.',
    icon: Eraser,
  },
  {
    title: 'Translating to universal schema',
    detail: 'Mapping bank-specific columns into consistent transaction fields.',
    icon: Rows3,
  },
  {
    title: 'Normalizing transaction dates',
    detail: 'Resolving statement-specific date formats into normalized dates.',
    icon: CalendarClock,
  },
  {
    title: 'Saving transactions',
    detail: 'Persisting the normalized transaction ledger for this document.',
    icon: Save,
  },
  {
    title: 'Building weekly index nodes',
    detail: 'Grouping transactions into searchable weekly knowledge nodes.',
    icon: GitBranch,
  },
  {
    title: 'Computing inflow and outflow',
    detail: 'Pre-computing deterministic totals and transaction counts.',
    icon: Calculator,
  },
  {
    title: 'Saving final document result',
    detail: 'Committing metadata, transactions, indexes, and batch summaries.',
    icon: FileCheck2,
  },
] as const

function nextMessageId() {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`
}

function asRecord(value: unknown): Record<string, any> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, any>
    : null
}

function firstString(...values: unknown[]) {
  return values.find(value => typeof value === 'string' && value.trim().length > 0) as string | undefined
}

function humanizeEventType(value?: string) {
  if (!value) return 'Working on your request'
  return value
    .replace(/[_-]+/g, ' ')
    .replace(/\b\w/g, character => character.toUpperCase())
}

function stepIdentity(message: Message) {
  const canonicalType = message.stepMetadata?.type
    ?.toLowerCase()
    .replace(/[_-](start|started|update|progress|complete|completed|done|end)$/, '')
  return [
    message.stepMetadata?.requestId,
    message.stepMetadata?.stage?.toLowerCase(),
    canonicalType,
    message.content.toLowerCase(),
  ].filter(Boolean).join('|')
}

function normalizeSocketEvent(value: unknown): Pick<Message, 'content' | 'type' | 'stepMetadata'> | null {
  if (typeof value === 'string') {
    const content = value.trim()
    return content ? { content, type: 'answer' } : null
  }

  const root = asRecord(value)
  if (!root) return null
  const nested = asRecord(root.data)
  const eventType = firstString(root.type, nested?.type)
  const normalizedType = eventType?.toLowerCase() || ''
  const stage = firstString(root.stage, nested?.stage)
  const normalizedStage = stage?.toLowerCase() || ''
  const answer = firstString(root.answer, nested?.answer)
  const response = firstString(root.response, nested?.response)
  const title = firstString(
    root.message,
    root.description,
    root.step,
    root.title,
    nested?.message,
    nested?.description,
    nested?.step,
    nested?.title,
  )
  const looksLikeStep = STEP_TYPE_PATTERN.test(normalizedType) || STEP_TYPE_PATTERN.test(normalizedStage)
  const explicitlyFinal = /answer|final|response|result/.test(normalizedType) && !looksLikeStep

  if (answer || (response && !looksLikeStep) || explicitlyFinal) {
    const content = answer || response || title
    return content ? { content, type: 'answer' } : null
  }

  if (looksLikeStep || title || stage) {
    const stateValue = firstString(root.status, nested?.status, eventType) || ''
    const status = ERROR_PATTERN.test(stateValue.toLowerCase())
      ? 'error'
      : COMPLETE_PATTERN.test(stateValue.toLowerCase())
        ? 'complete'
        : 'running'
    const content = title || humanizeEventType(stage || eventType)
    const nestedDetailEntries = nested
      ? Object.entries(nested).filter(([key]) => ![
          'type', 'stage', 'message', 'description', 'step', 'title',
          'answer', 'response', 'status', 'request_id', 'requestId',
        ].includes(key))
      : []
    const implicitDetails = nestedDetailEntries.length
      ? Object.fromEntries(nestedDetailEntries)
      : !nested && root.data !== undefined
        ? root.data
        : undefined
    const detailData = root.details ?? nested?.details ?? root.result ?? nested?.result ?? implicitDetails

    return {
      content,
      type: 'step',
      stepMetadata: {
        title: content,
        stage,
        data: detailData,
        type: eventType,
        requestId: firstString(root.request_id, root.requestId, nested?.request_id, nested?.requestId),
        status,
      },
    }
  }

  const content = response || title
  return content ? { content, type: 'answer' } : null
}

function groupMessages(messages: Message[]): RenderItem[] {
  const items: RenderItem[] = []

  for (const message of messages) {
    if (message.role === 'assistant' && message.type === 'step') {
      const previous = items.at(-1)
      if (previous?.kind === 'activity') {
        previous.steps.push(message)
      } else {
        items.push({ kind: 'activity', id: `activity-${message.id}`, steps: [message] })
      }
    } else {
      items.push({ kind: 'message', message })
    }
  }

  return items
}

function ThinkingStep({ message, isLast, isActive }: { message: Message; isLast: boolean; isActive: boolean }) {
  const metadata = message.stepMetadata
  const hasDetails = metadata?.data !== undefined || metadata?.requestId || metadata?.type
  const title = metadata?.title || message.content
  const stage = metadata?.stage?.toLowerCase() || ''
  const StepIcon = stage.includes('search') || stage.includes('retriev') ? FileSearch : Database
  const isRunning = isLast && isActive && metadata?.status !== 'error'
  const isError = metadata?.status === 'error'

  return (
    <div className="relative flex gap-2.5 pb-2.5 last:pb-0">
      {!isLast && <div className="absolute bottom-0 left-[7px] top-4 w-px bg-border" />}
      <span className={`relative z-10 mt-1 grid size-4 shrink-0 place-items-center rounded-full bg-background ${isError ? 'text-destructive' : isRunning ? 'text-foreground' : 'text-muted-foreground'}`}>
        {isRunning ? <CircleDashed className="size-3.5 animate-spin" /> : isError ? <AlertCircle className="size-3.5" /> : <StepIcon className="size-3" />}
      </span>
      {hasDetails ? (
        <details className="group/step min-w-0 flex-1">
          <summary className={`flex cursor-pointer list-none items-start gap-1 text-[12px] leading-5 marker:content-none hover:text-foreground ${isRunning ? 'text-foreground' : 'text-muted-foreground'}`}>
            <span>{title}</span>
            <ChevronRight className="mt-1 size-3 shrink-0 opacity-40 transition-transform group-open/step:rotate-90" />
          </summary>
          <div className="mt-1.5 overflow-hidden rounded-md border border-border bg-background">
            {metadata?.stage && (
              <div className="border-b border-border px-2.5 py-1.5 font-mono text-[9px] uppercase tracking-wider text-muted-foreground">
                {metadata.stage}
              </div>
            )}
            {metadata?.data !== undefined && (
              <pre className="max-h-44 overflow-auto p-2.5 font-mono text-[10px] leading-4 text-muted-foreground">
                {JSON.stringify(metadata.data, null, 2)}
              </pre>
            )}
            {(metadata?.type || metadata?.requestId) && (
              <div className="flex flex-wrap gap-x-3 border-t border-border px-2.5 py-1.5 font-mono text-[9px] text-muted-foreground">
                {metadata.type && <span>{metadata.type}</span>}
                {metadata.requestId && <span>id: {metadata.requestId}</span>}
              </div>
            )}
          </div>
        </details>
      ) : (
        <p className={`min-w-0 flex-1 text-[12px] leading-5 ${isRunning ? 'text-foreground' : 'text-muted-foreground'}`}>{title}</p>
      )}
    </div>
  )
}

function AgentActivity({ steps, isActive }: { steps: Message[]; isActive: boolean }) {
  const completedCount = steps.length

  return (
    <details open={isActive || undefined} className="group/activity max-w-xl">
      <summary className="flex w-fit cursor-pointer list-none items-center gap-2 rounded-md py-1 text-xs marker:content-none text-muted-foreground transition-colors hover:text-foreground">
        {isActive ? (
          <CircleDashed className="size-3.5 animate-spin text-foreground" />
        ) : (
          <CheckCircle2 className="size-3.5" />
        )}
        <span className="font-medium text-foreground">
          {isActive ? 'Working' : `Worked through ${completedCount} ${completedCount === 1 ? 'step' : 'steps'}`}
        </span>
        <ChevronDown className="size-3.5 transition-transform group-open/activity:rotate-180" />
      </summary>
      <div className="ml-1.5 mt-2 border-l border-border pl-3.5">
        {steps.map((step, index) => (
          <ThinkingStep
            key={step.id}
            message={step}
            isLast={index === steps.length - 1}
            isActive={isActive}
          />
        ))}
        {isActive && steps.length === 0 && (
          <p className="text-xs text-muted-foreground">Planning the next action…</p>
        )}
      </div>
    </details>
  )
}

function ProcessingPipeline({ fileNames }: { fileNames?: string[] }) {
  const files = fileNames?.length ? fileNames : ['Bank statement.pdf']
  const totalStages = files.length * PDF_PROCESSING_STEPS.length
  const [cursor, setCursor] = useState(0)

  useEffect(() => {
    const timer = window.setInterval(() => {
      setCursor(current => Math.min(current + 1, totalStages - 1))
    }, 1050)
    return () => window.clearInterval(timer)
  }, [totalStages])

  const activeFileIndex = Math.min(
    Math.floor(cursor / PDF_PROCESSING_STEPS.length),
    files.length - 1,
  )
  const activeStepIndex = cursor % PDF_PROCESSING_STEPS.length
  const progress = Math.min(96, Math.round(((cursor + 0.4) / totalStages) * 100))

  return (
    <div className="mx-auto flex min-h-full w-full max-w-3xl items-center px-5 py-8 sm:px-8">
      <div className="w-full">
        <div className="flex items-start justify-between gap-6">
          <div>
            <div className="flex items-center gap-2 text-[11px] font-medium uppercase tracking-[0.13em] text-muted-foreground">
              <CircleDashed className="size-3.5 animate-spin text-foreground" />
              Live processing
            </div>
            <h2 className="mt-3 text-2xl font-semibold tracking-[-0.025em] sm:text-3xl">
              Preparing your statement{files.length === 1 ? '' : 's'}
            </h2>
            <p className="mt-2 text-sm leading-6 text-muted-foreground">
              The agent is converting {files.length === 1 ? 'this file' : `${files.length} files`} into a verified, searchable ledger.
            </p>
          </div>
          <span className="shrink-0 font-mono text-xs tabular-nums text-muted-foreground">{progress}%</span>
        </div>

        <div className="mt-5 h-px overflow-hidden bg-border">
          <div className="h-full bg-foreground transition-[width] duration-700 ease-out" style={{ width: `${progress}%` }} />
        </div>

        <div className="mt-5 flex flex-wrap gap-x-4 gap-y-2 border-b border-border/70 pb-4">
          {files.map((file, index) => {
            const complete = index < activeFileIndex
            const active = index === activeFileIndex
            return (
              <span key={`${file}-${index}`} className={`flex min-w-0 items-center gap-1.5 text-[11px] ${active ? 'text-foreground' : 'text-muted-foreground'}`}>
                {complete ? <CheckCircle2 className="size-3.5 text-emerald-700" /> : active ? <CircleDashed className="size-3.5 animate-spin" /> : <span className="size-1.5 rounded-full bg-border" />}
                <span className="max-w-44 truncate">{file.replace(/\.pdf$/i, '')}</span>
              </span>
            )
          })}
        </div>

        <div className="mt-5">
          <p className="mb-4 flex items-center gap-2 text-xs font-medium">
            <FileSearch className="size-3.5 text-muted-foreground" />
            {files[activeFileIndex]}
          </p>
          <div>
            {PDF_PROCESSING_STEPS.map((step, index) => {
              const complete = index < activeStepIndex
              const active = index === activeStepIndex
              const StepIcon = step.icon
              return (
                <div key={step.title} className="relative flex gap-3 pb-3 last:pb-0">
                  {index < PDF_PROCESSING_STEPS.length - 1 && (
                    <span className={`absolute bottom-0 left-[9px] top-5 w-px ${complete ? 'bg-foreground/30' : 'bg-border'}`} />
                  )}
                  <span className={`relative z-10 mt-0.5 grid size-5 shrink-0 place-items-center rounded-full bg-background ${complete ? 'text-emerald-700' : active ? 'text-foreground' : 'text-muted-foreground/45'}`}>
                    {complete ? <Check className="size-3.5" /> : active ? <Loader2 className="size-3.5 animate-spin" /> : <StepIcon className="size-3.5" />}
                  </span>
                  <div className={`min-w-0 pt-px transition-opacity ${active || complete ? 'opacity-100' : 'opacity-45'}`}>
                    <p className="text-[12px] font-medium leading-5">{step.title}</p>
                    {active && <p className="mt-0.5 max-w-xl text-[11px] leading-4 text-muted-foreground">{step.detail}</p>}
                  </div>
                </div>
              )
            })}
          </div>
        </div>

        <p className="mt-5 border-t border-border/70 pt-4 text-[10px] leading-4 text-muted-foreground">
          This view remains active until the backend reports that every file in the batch is complete.
        </p>
      </div>
    </div>
  )
}

export function ChatInterface({
  batchId,
  documentName,
  status,
  errorMessage,
  result,
  fileNames,
}: ChatInterfaceProps) {
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [isHistoryLoading, setIsHistoryLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [isConnected, setIsConnected] = useState(false)
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const messagesContainerRef = useRef<HTMLDivElement>(null)
  const wsRef = useRef<WebSocket | null>(null)

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({
      behavior: 'smooth',
      block: 'end',
    })
  }

  useLayoutEffect(() => {
    scrollToBottom()
  }, [messages])

  useEffect(() => {
    if (!batchId || status !== 'ready') {
      setMessages([])
      setIsConnected(false)
      setError(null)
      return
    }

    let cancelled = false
    setMessages([])
    setIsHistoryLoading(true)

    const connectWebSocket = () => {
      if (cancelled) return
      try {
        const baseUrl = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000/api/v1'
        const wsBaseUrl = baseUrl.replace(/^http/, 'ws')
        const wsUrl = `${wsBaseUrl}/batches/${batchId}/query`
        wsRef.current = new WebSocket(wsUrl)

        wsRef.current.onopen = () => {
          setIsConnected(true)
          setError(null)
        }

        wsRef.current.onmessage = event => {
          try {
            let payload: unknown = event.data
            try {
              payload = JSON.parse(event.data)
            } catch {
              // Plain-text answers are valid WebSocket messages too.
            }

            const normalized = normalizeSocketEvent(payload)
            if (!normalized) return

            const incoming: Message = {
              id: nextMessageId(),
              role: 'assistant',
              content: normalized.content,
              timestamp: new Date(),
              type: normalized.type,
              stepMetadata: normalized.stepMetadata,
            }

            setMessages(previous => {
              if (incoming.type === 'answer') {
                return [
                  ...previous.map(message => message.type === 'step' && message.stepMetadata?.status === 'running'
                    ? { ...message, stepMetadata: { ...message.stepMetadata, status: 'complete' as const } }
                    : message),
                  incoming,
                ]
              }

              const incomingIdentity = stepIdentity(incoming)
              const duplicateIndex = previous.findLastIndex(message => {
                if (message.role !== 'assistant' || message.type !== 'step') return false
                return stepIdentity(message) === incomingIdentity
              })

              if (duplicateIndex >= 0) {
                return previous.map((message, index) => index === duplicateIndex
                  ? { ...message, ...incoming, id: message.id }
                  : message)
              }

              return [...previous, incoming]
            })

            const isTerminalRunEvent = incoming.type === 'step'
              && incoming.stepMetadata?.status === 'complete'
              && /query|request|run/.test(incoming.stepMetadata.type?.toLowerCase() || '')
            if (incoming.type === 'answer' || isTerminalRunEvent) setIsLoading(false)
          } catch (err) {
            console.error('Failed to parse WebSocket payload:', err)
          }
        }

        wsRef.current.onerror = error => {
          console.error('WebSocket error:', error)
          setError('Connection error. Please check your API endpoint.')
          setIsConnected(false)
          setIsLoading(false)
        }

        wsRef.current.onclose = () => {
          setIsConnected(false)
          setIsLoading(wasLoading => {
            if (wasLoading) setError('The connection closed before the answer finished. Please try again.')
            return false
          })
        }
      } catch (err) {
        console.error('Failed to connect:', err)
        setError('Failed to connect to server. Please check the API endpoint.')
        setIsConnected(false)
      }
    }

    const loadConversation = async () => {
      const baseUrl = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000/api/v1'
      try {
        const response = await fetch(`${baseUrl}/batches/${batchId}/messages`)
        if (!response.ok) throw new Error(`History request failed with ${response.status}`)
        const payload = await response.json()
        const history = payload?.data?.messages
        if (!cancelled && Array.isArray(history)) {
          setMessages(history.map((message: Record<string, unknown>) => ({
            id: String(message.id),
            role: message.role === 'assistant' ? 'assistant' : 'user',
            type: message.role === 'assistant' ? 'answer' : undefined,
            content: String(message.content || ''),
            timestamp: new Date(String(message.created_at || Date.now())),
          })))
        }
      } catch (historyError) {
        console.error('Failed to load conversation history:', historyError)
        if (!cancelled) setError('Conversation history could not be loaded. You can still continue chatting.')
      } finally {
        if (!cancelled) {
          setIsHistoryLoading(false)
          connectWebSocket()
        }
      }
    }

    void loadConversation()

    return () => {
      cancelled = true
      if (wsRef.current) {
        wsRef.current.close()
        wsRef.current = null
      }
    }
  }, [batchId, status])

  const handleSendMessage = (e: React.FormEvent) => {
    e.preventDefault()
    if (!input.trim() || !isConnected || isLoading || status !== 'ready') return

    const userMessage: Message = {
      id: nextMessageId(),
      role: 'user',
      content: input.trim(),
      timestamp: new Date(),
    }

    setMessages(prev => [...prev, userMessage])
    setInput('')
    setIsLoading(true)
    setError(null)

    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(
        JSON.stringify({
          request_id: userMessage.id,
          query: userMessage.content,
        })
      )
    } else {
      setError('Not connected. Please refresh and try again.')
      setIsLoading(false)
    }
  }

  const canChat = status === 'ready' && isConnected
  const suggestions = [
    'Summarize this statement',
    'What are the largest transactions?',
    'Find unusual spending patterns',
  ]
  const renderItems = groupMessages(messages)
  const hasTrailingActivity = renderItems.at(-1)?.kind === 'activity'

  return (
    <div className="flex min-h-0 flex-1 bg-background">
      <div className="flex min-w-0 flex-1 flex-col">
      <div ref={messagesContainerRef} className="min-h-0 flex-1 overflow-y-auto">
        {status === 'uploading' || status === 'processing' ? (
          <ProcessingPipeline fileNames={fileNames} />
        ) : isHistoryLoading ? (
          <div className="flex h-full items-center justify-center gap-2 text-sm text-muted-foreground">
            <Loader2 className="size-4 animate-spin" />
            Loading conversation…
          </div>
        ) : messages.length === 0 ? (
          <div className="mx-auto flex h-full w-full max-w-3xl items-center px-5 py-10 sm:px-8">
            <div className="w-full">
              <span className="mb-5 grid size-11 place-items-center rounded-xl border border-border bg-muted/50 shadow-xs">
                {status === 'ready' ? (
                  <Sparkles className="size-5" />
                ) : status === 'error' ? (
                  <AlertCircle className="size-5 text-destructive" />
                ) : (
                  <Loader2 className="size-5 animate-spin" />
                )}
              </span>
              <h2 className="text-balance text-2xl font-semibold tracking-[-0.025em] sm:text-3xl">
                {status === 'ready'
                  ? 'What would you like to know?'
                  : status === 'error'
                    ? 'Unable to open this batch'
                    : 'Reading your document…'}
              </h2>
              <p className="mt-2 max-w-xl text-sm leading-6 text-muted-foreground">
                {status === 'ready'
                  ? `I can inspect ${documentName.replace(/\.pdf$/i, '')}, trace relevant transactions, and explain how I arrived at the answer.`
                  : status === 'error'
                    ? errorMessage || 'Check the batch ID and try again from a new analysis.'
                    : 'I’m extracting transactions and building a searchable view. You can start asking questions when indexing finishes.'}
              </p>
              {status === 'ready' && (
                <div className="mt-7 grid gap-2 sm:grid-cols-3">
                  {suggestions.map(suggestion => (
                    <button
                      key={suggestion}
                      onClick={() => setInput(suggestion)}
                      className="rounded-xl border border-border bg-card px-3.5 py-3 text-left text-xs leading-5 text-muted-foreground shadow-xs transition-all hover:-translate-y-0.5 hover:border-foreground/20 hover:text-foreground hover:shadow-sm"
                    >
                      {suggestion}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
        ) : (
          <div className="mx-auto w-full max-w-3xl space-y-8 px-5 py-8 sm:px-8">
            {renderItems.map((item, index) => {
              if (item.kind === 'activity') {
                const isActive = isLoading && index === renderItems.length - 1
                return <AgentActivity key={item.id} steps={item.steps} isActive={isActive} />
              }

              const message = item.message
              return (
                <div
                  key={message.id}
                  className={message.role === 'user' ? 'flex justify-end' : ''}
                >
                  {message.role === 'user' ? (
                  <div className="max-w-[85%] rounded-2xl rounded-br-md bg-foreground px-4 py-2.5 text-sm leading-6 text-background shadow-sm">
                    <p className="whitespace-pre-wrap break-words">{message.content}</p>
                  </div>
                  ) : (
                  <div className="flex gap-3">
                    <span className="mt-0.5 grid size-6 shrink-0 place-items-center rounded-full bg-foreground text-background">
                      <Check className="size-3.5" />
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="markdown-answer text-[15px] leading-7 text-foreground">
                        <ReactMarkdown
                          remarkPlugins={[remarkGfm]}
                          components={{
                            a: ({ children, ...props }) => (
                              <a {...props} target="_blank" rel="noreferrer noopener">
                                {children}
                              </a>
                            ),
                          }}
                        >
                          {message.content}
                        </ReactMarkdown>
                      </div>
                      <p className="mt-2 text-[11px] text-muted-foreground">
                        {message.timestamp.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                      </p>
                    </div>
                  </div>
                  )}
                </div>
              )
            })}
            {isLoading && !hasTrailingActivity && (
              <div aria-live="polite">
                <AgentActivity steps={[]} isActive />
              </div>
            )}
            <div ref={messagesEndRef} />
          </div>
        )}
      </div>

      {error && (
        <div className="border-t border-destructive/20 bg-destructive/5 px-5 py-3">
          <div className="mx-auto flex max-w-3xl items-center gap-2 text-sm text-destructive">
            <AlertCircle className="size-4 shrink-0" />
            <span>{error}</span>
          </div>
        </div>
      )}

      <div className="shrink-0 bg-gradient-to-t from-background via-background to-transparent px-4 pb-4 pt-3 sm:px-6 sm:pb-6">
        <form onSubmit={handleSendMessage} className="mx-auto flex max-w-3xl items-end gap-2 rounded-2xl border border-border bg-card p-2 shadow-[0_10px_35px_-15px_oklch(0_0_0/0.22)] focus-within:border-foreground/20">
          <textarea
            value={input}
            onChange={e => setInput(e.target.value)}
            placeholder={
              canChat
                ? 'Ask a question about your statement...'
                : 'Waiting for processing...'
            }
            disabled={!canChat || isLoading}
            rows={1}
            className="max-h-32 min-h-10 flex-1 resize-none bg-transparent px-3 py-2.5 text-sm leading-5 text-foreground outline-none placeholder:text-muted-foreground disabled:opacity-50"
            onKeyDown={e => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault()
                handleSendMessage(e as any)
              }
            }}
          />
          <button
            type="submit"
            disabled={!canChat || isLoading || !input.trim()}
            className="grid size-10 shrink-0 place-items-center rounded-xl bg-foreground text-background transition-all hover:opacity-80 disabled:cursor-not-allowed disabled:opacity-25"
            aria-label="Send message"
          >
            {isLoading ? (
              <Loader2 className="size-4 animate-spin" />
            ) : (
              <Send className="size-4" />
            )}
          </button>
        </form>
        <p className="mx-auto mt-2 max-w-3xl text-center text-[10px] text-muted-foreground">
          Answers are generated from your document. Verify important financial details.
        </p>
      </div>
      </div>
      <AccountDetails result={result} />
    </div>
  )
}
