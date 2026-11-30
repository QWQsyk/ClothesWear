import type { Metadata } from "next";
import "./globals.css";
import AuthGate from "@/components/AuthGate";

export const metadata: Metadata = {
  title: "ATELIER CLOTHESWEAR · 私人数字衣橱与明日穿搭造型师",
  description:
    "本地私人衣橱管理、AI 自动抠图与审美打标、结合明日天气与身材季型的穿搭推荐系统",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="zh-CN">
      <body className="min-h-screen bg-linen text-charcoal selection:bg-terracotta/20">
        <AuthGate>{children}</AuthGate>
      </body>
    </html>
  );
}
