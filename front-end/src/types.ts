// Shapes of the JSON objects the back-end sends. Keep in sync with the
// Django serializers (accounts/serializers.py, positions/serializers.py).

export interface User {
  id: number
  email: string
  first_name: string
  last_name: string
  country: string // two-letter code, e.g. 'US' ('' = not set); names in config/countries.ts
  identity: string
  address: string
  phone: string
  linkedin_url: string
  website: string
  photo: string | null // URL of the uploaded photo
  email_verified: boolean
}

export interface AuthResponse {
  token: string
  user: User
}

export interface AuthConfig {
  google_client_id: string
  apple_client_id: string
  apple_redirect_uri: string
}

export type PositionCategory =
  | 'pcb'
  | '3d'
  | 'character'
  | 'annotation'
  | 'ai_training'
  | 'evaluation'
  | 'qa'
  | 'other'

/** A role on the Careers page. List fields (highlights, ...) come from one-item-per-line text in the DB. */
export interface Position {
  id: number
  title: string
  outline: string
  highlights: string[]
  description: string
  responsibilities: string[]
  requirements: string[]
  why_apply: string[]
  plugin_description: string
  image: string | null
  instruction_guideline: string
  category: PositionCategory
  category_label: string
  employment_type: 'contract' | 'part_time' | 'full_time'
  employment_type_label: string
  location: string
  countries: string
  pay: string
  is_active: boolean // true when the position has a qualification test link (set on the admin pages)
}

/** Hiring steps, in order (back-end: positions/models.py -> Application.Stage). */
export type Stage = 1 | 2 | 3 | 4 | 5

export interface Application {
  id: number
  position: number
  position_title: string
  full_name: string
  email: string
  phone: string
  location: string
  related_experience: string
  resume: string | null
  motivation: string
  availability: string
  stage: Stage
  stage_label: string
  status: 'in_progress' | 'on_hold' | 'rejected' | 'withdrawn'
  status_label: string
  id_verified: boolean
  admin_note: string
  /** Filled in only once the application reached the Qualification test step. */
  test_instructions: string
  test_form_link: string
  /** "form" = Google Form (test_form_link), "trading" = built-in trading test (/portal/trading-test/<id>). */
  test_kind: 'form' | 'trading'
  /** When they first clicked "Start the test" (null = never). */
  test_opened_at: string | null
  /** Ticked by an admin once their answers are in the Google Form. */
  test_submitted: boolean
  created_at: string
  updated_at: string
}

export interface PortalSummary {
  stats: { available_projects: number; assigned_tasks: number; completed_this_week: number; earnings: string }
  recent_activity: {
    kind: 'task_approved' | 'task_rejected' | 'task_submitted' | 'training' | 'application'
    title: string
    detail: string
    at: string
  }[]
}

export interface TrainingModule {
  id: number
  title: string
  description: string
  url: string
  duration: string
  completed_at: string | null
}

export interface Project {
  id: number
  name: string
  description: string
  pay_per_task: string
  status: 'active' | 'paused' | 'completed'
  status_label: string
  my_open_tasks: number
  my_done_tasks: number
}

export interface Task {
  id: number
  project: number
  project_name: string
  title: string
  instructions: string
  link: string
  amount: string
  status: 'assigned' | 'submitted' | 'approved' | 'rejected'
  status_label: string
  review_note: string
  assigned_at: string
  submitted_at: string | null
  reviewed_at: string | null
}

export interface Testimonial {
  id: number
  kind: 'vendor' | 'user'
  quote: string
  author_name: string
  author_title: string
  organization: string
  photo: string | null
}

export interface Faq {
  id: number
  question: string
  answer: string
}

/* ---------- Built-in trading test (back-end: tradingtest app) ---------- */

/** One candle as shown: [open, high, low, close], prices rescaled (last warm-up close = 100). */
export type Candle = [number, number, number, number]

export interface TradingRules {
  starting_equity: number
  max_risk_pct: number
  max_drawdown_pct: number
  max_leverage: number
  fee_pct: number
  slippage_pct: number
  seconds_per_bar: number
}

export interface TradingOverview {
  application: number
  position_title: string
  state: 'not_started' | 'trading' | 'questions' | 'finished' | 'retake'
  /** 1 = first try, 2 = first retake, ... (0 = not started) */
  attempt_number: number
  ready: boolean
  runs: { order: number; status: 'not_started' | 'running' | 'finished'; play_bars: number; seconds: number }[]
  rules: TradingRules
}

/** History view of a scenario: 1w = 1-hour, 1m = 4-hour, 3m = 12-hour, 6m = daily candles. */
export type HistoryRange = '1w' | '1m' | '3m' | '6m'

export interface TradingHistory {
  range: HistoryRange
  label: string
  bar_minutes: number
  candles: Candle[]
  /** grouped candle where this scenario's replay begins (null = not started yet) */
  replay_start: number | null
  days_shown: number
  /** false = the price data doesn't go back the whole range */
  complete: boolean
}

export interface TestTrade {
  number: number
  side: 'long' | 'short'
  risk_pct: number
  quantity: number
  reasoning: string
  placed_bar: number
  entry_bar: number | null
  entry_price: number | null
  stop: number
  initial_stop: number
  take_profit: number | null
  exit_bar: number | null
  exit_price: number | null
  exit_reason: '' | 'stop' | 'target' | 'manual' | 'end'
  pnl: number | null
  r_multiple: number | null
  pending: boolean
  closing: boolean
  unrealized: number | null
}

export interface TradingRunState {
  order: number
  total_runs: number
  status: 'not_started' | 'running' | 'finished'
  total_bars: number
  warmup_bars: number
  revealed: number
  seconds_per_bar: number
  next_bar_in: number | null
  candles: Candle[]
  starting_equity: number
  equity: number
  max_drawdown_pct: number
  rule_breaks: string[]
  open_trade: TestTrade | null
  trades: TestTrade[]
}

export interface TestQuestion {
  key: string
  kind: 'multi' | 'single' | 'text'
  prompt: string
  options?: string[]
  points: number
}

export interface AgentTrade {
  number: number
  side: 'long' | 'short'
  entry_bar: number
  entry: number
  stop: number | null
  stop_moved_to?: number
  risk: string
  exit_bar: number
  exit: number
  exit_reason: string
  note: string
  result_pct: number
}

export interface TradingQuestions {
  review: { intro: string; candles: Candle[]; warmup_bars: number; agent_trades: AgentTrade[]; questions: TestQuestion[] }
  audit: { text: string; questions: TestQuestion[] }
}

export type TestAnswers = Record<string, { selected: number[]; text: string }>

/** A file shared with the logged-in user (admin → Files for users). */
export interface SharedFileInfo {
  token: string
  /** the personal link's path, e.g. /files/tony-hoge/NDA_k7x2m9qa4f */
  path: string
  title: string
  description: string
  file_name: string
  size: number
  state: 'open' | 'not_yet' | 'ended' | 'off'
  available_from: string
  /** null = no end */
  available_until: string | null
  download_count: number
}
