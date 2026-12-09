import "./globals.css";

export const metadata = {
  title: "Zephyr — Voice Activated AI Agent",
  description: "Voice activated AI research assistant",
  appleWebApp: { capable: true, statusBarStyle: "black-translucent", title: "Zephyr" },
};

export const viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  interactiveWidget: "resizes-content",
  themeColor: "#050711",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en" className="dark">
      <body>{children}</body>
    </html>
  );
}
