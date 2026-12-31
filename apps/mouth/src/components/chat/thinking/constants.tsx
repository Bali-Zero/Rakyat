import {
  Search,
  Database,
  Calculator,
  Globe,
  Users,
  Sparkles,
  BookOpen,
  Scale,
  Zap,
  Network,
  DollarSign,
  Brain,
} from "lucide-react";
import { ThinkingPhrase } from "./types";

// Collection display names for user-friendly messages
export const COLLECTION_NAMES: Record<string, string> = {
  visa_oracle: "visa documents",
  legal_unified: "legal regulations",
  tax_genius: "tax regulations",
  kbli_2025_final: "KBLI codes",
  balizero_news: "regulatory updates",
  bali_zero_pricing_hybrid: "price list",
  training_conversations_hybrid: "previous conversations",
  immigration_circulars: "immigration circulars",
};

// Map tool names to icons
export const TOOL_ICONS: Record<string, React.ReactNode> = {
  vector_search: <Search className="w-3.5 h-3.5" />,
  knowledge_graph_search: <Network className="w-3.5 h-3.5" />,
  database_query: <Database className="w-3.5 h-3.5" />,
  web_search: <Globe className="w-3.5 h-3.5" />,
  calculator: <Calculator className="w-3.5 h-3.5" />,
  get_pricing: <DollarSign className="w-3.5 h-3.5" />,
  team_knowledge: <Users className="w-3.5 h-3.5" />,
  search_team_member: <Users className="w-3.5 h-3.5" />,
  get_team_members_list: <Users className="w-3.5 h-3.5" />,
  generate_image: <Sparkles className="w-3.5 h-3.5" />,
};

export const DEFAULT_TOOL = {
  icon: <Brain className="w-3.5 h-3.5" />,
  label: "Processing",
};

// Fun thinking phrases that rotate
export const THINKING_PHRASES: ThinkingPhrase[] = [
  {
    text: "Analyzing your question...",
    icon: <Sparkles className="w-4 h-4" />,
  },
  {
    text: "Consulting Indonesian regulations...",
    icon: <Scale className="w-4 h-4" />,
  },
  {
    text: "Searching through documents...",
    icon: <BookOpen className="w-4 h-4" />,
  },
  {
    text: "Cross-referencing sources...",
    icon: <Search className="w-4 h-4" />,
  },
  { text: "Building your answer...", icon: <Zap className="w-4 h-4" /> },
];

// Indonesian interjections - casual, friendly phrases
export const INDONESIAN_INTERJECTIONS = [
  "Sabar ya, Pak/Bu...",
  "Ditunggu sebentar...",
  "Sedang diproses...",
  "Bentar lagi siap...",
  "Lagi dicari dulu...",
  "Mohon tunggu ya...",
  "Sebentar lagi...",
  "Santai dulu...",
];
