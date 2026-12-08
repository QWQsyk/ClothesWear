export type GarmentCategory =
  | "tops"
  | "outerwear"
  | "bottoms"
  | "one_piece"
  | "shoes"
  | "accessories";

export interface Garment {
  id: number;
  name: string;
  category: GarmentCategory;
  sub_category: string;
  original_image_path: string;
  cutout_image_path: string;
  prefer_original: boolean;
  primary_color: string;
  primary_color_hex: string;
  secondary_color?: string;
  secondary_color_hex?: string;
  color_temp: string;
  material: string;
  fit_type: string;
  seasons: string[];
  temp_min: number;
  temp_max: number;
  style_tags: string[];
  occasions: string[];
  ai_description: string;
  wear_count: number;
  last_worn_date?: string | null;
  is_favorite: boolean;
  is_demo: boolean;
  tags_confirmed?: boolean;
  review_reasons?: string[];
  target_gender?: "male" | "female" | "unisex";
}

export interface CanvasItem {
  garment_id: number;
  name: string;
  category: string;
  image_url: string;
  x: number;
  y: number;
  scale: number;
  rotation: number;
  z_index: number;
}

export interface Outfit {
  id: number;
  title: string;
  subtitle: string;
  occasion: string;
  mood: string;
  weather_snapshot: WeatherInfo;
  garment_ids: number[];
  garments: {
    id: number;
    name: string;
    category: string;
    sub_category: string;
    primary_color: string;
    primary_color_hex: string;
    material: string;
    fit_type: string;
    image_url: string;
  }[];
  role_mapping: Record<string, number>;
  canvas_layout: CanvasItem[];
  tryon_image_path?: string;
  color_palette: { name: string; hex: string }[];
  styling_reason: string;
  proportion_analysis: string;
  styling_tips: string;
  aesthetic_score: number;
  source?: "rules" | "stylist";
  theme?: string;
  chat_history: { role: "user" | "assistant"; content: string }[];
  is_saved: boolean;
  user_feedback?: "like" | "dislike" | null;
  user_feedback_reason?: string;
  taste_note?: string;
  tryon_cleared?: boolean;
  created_at?: string;
}

export interface WeatherInfo {
  city: string;
  date: string;
  temp_min: number;
  temp_max: number;
  weather_code?: number;
  weather_desc: string;
  weather_icon: string;
  rain_prob?: number;
  wind_kmh?: number;
  feels_min?: number;
  feels_max?: number;
  advice?: string;
  source?: string;
}

export interface UserProfile {
  id?: number;
  nickname: string;
  gender?: "male" | "female" | "unisex";
  gender_style: string;
  height_cm: number;
  weight_kg: number;
  body_shape: string;
  body_notes: string;
  skin_tone: string;
  preferred_styles: string[];
  avoid_elements: string;
  city_name: string;
  city_display: string;
  city_lat: number;
  city_lon: number;
  body_photos: { id: string; url: string; label: string }[];
  thermal_bias?: number;
}

export interface AISettings {
  id?: number;
  active_provider: "cloud_openai" | "local_ollama";
  openai_preset: string;
  openai_base_url: string;
  openai_api_key: string;
  openai_vision_model: string;
  openai_text_model: string;
  openai_image_model: string;
  text_base_url?: string;
  text_api_key?: string;
  ollama_base_url: string;
  ollama_vision_model: string;
  cooldown_days: number;
}

export interface ProviderPreset {
  id: string;
  name: string;
  base_url: string;
  vision_model: string;
  text_model: string;
  image_model: string;
  desc: string;
}

export const CATEGORY_META: {
  id: "all" | GarmentCategory;
  label: string;
  en: string;
}[] = [
  { id: "all", label: "全部藏品", en: "ALL ARCHIVE" },
  { id: "tops", label: "上衣", en: "TOPS" },
  { id: "outerwear", label: "外套", en: "OUTERWEAR" },
  { id: "bottoms", label: "下装", en: "BOTTOMS" },
  { id: "one_piece", label: "连身/裙装", en: "ONE-PIECE" },
  { id: "shoes", label: "鞋履", en: "FOOTWEAR" },
  { id: "accessories", label: "包袋配饰", en: "ACCESSORIES" },
];

export const CATEGORY_NAME_MAP: Record<string, string> = {
  tops: "上衣",
  outerwear: "外套",
  bottoms: "下装",
  one_piece: "连身/裙装",
  shoes: "鞋履",
  accessories: "包袋配饰",
};
