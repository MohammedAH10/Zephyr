---
name: Lumina VUI
colors:
  surface: '#131314'
  surface-dim: '#131314'
  surface-bright: '#3a393a'
  surface-container-lowest: '#0e0e0f'
  surface-container-low: '#1c1b1c'
  surface-container: '#201f20'
  surface-container-high: '#2a2a2b'
  surface-container-highest: '#353436'
  on-surface: '#e5e2e3'
  on-surface-variant: '#c4c7c8'
  inverse-surface: '#e5e2e3'
  inverse-on-surface: '#313031'
  outline: '#8e9192'
  outline-variant: '#444748'
  surface-tint: '#c6c6c6'
  primary: '#fdfdfc'
  on-primary: '#2f3131'
  primary-container: '#e0e0e0'
  on-primary-container: '#626363'
  inverse-primary: '#5d5f5f'
  secondary: '#c0c1ff'
  on-secondary: '#1000a9'
  secondary-container: '#3131c0'
  on-secondary-container: '#b0b2ff'
  tertiary: '#fffcff'
  on-tertiary: '#490080'
  tertiary-container: '#efd8ff'
  on-tertiary-container: '#8932d7'
  error: '#ffb4ab'
  on-error: '#690005'
  error-container: '#93000a'
  on-error-container: '#ffdad6'
  primary-fixed: '#e2e2e2'
  primary-fixed-dim: '#c6c6c6'
  on-primary-fixed: '#1a1c1c'
  on-primary-fixed-variant: '#454747'
  secondary-fixed: '#e1e0ff'
  secondary-fixed-dim: '#c0c1ff'
  on-secondary-fixed: '#07006c'
  on-secondary-fixed-variant: '#2f2ebe'
  tertiary-fixed: '#f0dbff'
  tertiary-fixed-dim: '#ddb7ff'
  on-tertiary-fixed: '#2c0051'
  on-tertiary-fixed-variant: '#6900b3'
  background: '#131314'
  on-background: '#e5e2e3'
  surface-variant: '#353436'
typography:
  headline-xl:
    fontFamily: Sora
    fontSize: 48px
    fontWeight: '700'
    lineHeight: 56px
    letterSpacing: -0.02em
  headline-lg:
    fontFamily: Sora
    fontSize: 32px
    fontWeight: '600'
    lineHeight: 40px
    letterSpacing: -0.01em
  headline-lg-mobile:
    fontFamily: Sora
    fontSize: 24px
    fontWeight: '600'
    lineHeight: 32px
  body-md:
    fontFamily: Plus Jakarta Sans
    fontSize: 16px
    fontWeight: '400'
    lineHeight: 24px
  body-sm:
    fontFamily: Plus Jakarta Sans
    fontSize: 14px
    fontWeight: '400'
    lineHeight: 20px
  label-caps:
    fontFamily: Geist
    fontSize: 12px
    fontWeight: '600'
    lineHeight: 16px
    letterSpacing: 0.1em
rounded:
  sm: 0.25rem
  DEFAULT: 0.5rem
  md: 0.75rem
  lg: 1rem
  xl: 1.5rem
  full: 9999px
spacing:
  unit: 8px
  container-padding-mobile: 24px
  container-padding-desktop: 64px
  gutter: 24px
  orb-size-lg: 320px
  orb-size-sm: 48px
---

## Brand & Style
The design system is defined by an **Ultra-Modern / Glassmorphic** aesthetic, tailored for high-end voice user interfaces. It balances the ethereal nature of AI with the precision of premium hardware.

The brand personality is **intelligent, serene, and responsive**. It avoids traditional flat surfaces in favor of depth created through background blurs, luminous gradients, and "ethereal" light sources. The core visual metaphor is the "Orb"—a living, breathing entity that pulses with light and color, serving as the primary interaction focal point. 

The UI should feel like a transparent layer of glass floating over a cosmic void, where information is revealed through light rather than just ink.

## Colors
The palette is centered on a "Deep Space" foundation, using an almost-black neutral to provide maximum contrast for glowing elements.

- **Primary (Lumina White):** An off-white used for high-contrast typography and essential icons. It provides a crisp, professional feel.
- **Secondary (Ether Blue):** A vibrant, glowing blue used for active states and primary orb pulses.
- **Tertiary (Aurora Purple):** A soft violet used for secondary accents and depth-building gradients.
- **Surface Tints:** Instead of grey, surfaces use deep indigo-tinted blacks to maintain a premium "ink" look.
- **Gradients:** Use linear gradients (45deg) mixing Ether Blue and Aurora Purple at low opacities (10-20%) for glass panels.

## Typography
Typography in this design system prioritizes legibility against dark, blurred backgrounds. 

**Sora** is used for headlines to provide a geometric, tech-forward feel with high contrast. **Plus Jakarta Sans** provides a softer, more humanistic touch for body copy, ensuring the VUI feels approachable. For technical data and UI metadata, **Geist** offers a monospaced-adjacent precision that reinforces the "developer-grade" intelligence of the VUI. 

Use wide tracking on labels to create an editorial, premium feel. Headlines should use tight tracking to appear impactful and modern.

## Layout & Spacing
The layout follows a **Fluid Grid** model with extreme generous margins to emphasize the "floating" nature of the UI.

- **Desktop:** 12-column grid, 64px side margins. Content is often centered to draw focus toward the central VUI Orb.
- **Mobile:** 4-column grid, 24px side margins.
- **Z-Axis Spacing:** Use 8px base units for padding. Panels should feel expansive, with inner padding rarely dropping below 32px to maintain the luxurious, minimalist aesthetic.

The VUI Orb typically occupies the lower third of the screen on mobile and the center-point on desktop, acting as the anchor for all layout transitions.

## Elevation & Depth
Depth is not communicated through traditional shadows, but through **Backdrop Blurs** and **Rim Lighting**.

1.  **The Glass Layer:** All containers use a `backdrop-filter: blur(20px)` with a 1px border. The border is a top-to-bottom linear gradient (White at 20% opacity to White at 5% opacity) to simulate light hitting the edge of a glass pane.
2.  **The Glow (Ambient):** Surfaces "glow" rather than "shadow." Use a soft, high-spread outer glow (`#6366F1` at 10% opacity) for active or elevated elements.
3.  **The Orb:** The VUI Orb uses multiple layered radial gradients with a "mesh" effect. It should appear as a 3D sphere of light, using "Screen" or "Color Dodge" blend modes against the dark background.

## Shapes
The shape language is sophisticated and organic. 

Standard components like input fields and buttons use a **0.5rem (8px)** corner radius to maintain a structural, modern look. However, "Container" elements (cards, main panels) use larger, more sweeping radii (**1.5rem / 24px**) to feel like high-end industrial design. 

The "Orb" and high-priority action buttons (like "Speak") are always **Pill-shaped or Circular** to differentiate "Active Intelligence" from "Static Data."

## Components
- **The Orb:** The centerpiece. It should have a soft, pulsing animation. When listening, it expands and gains a secondary purple glow. When processing, it rotates with a blurred mesh texture.
- **Glass Buttons:** Background of `white at 10%`, 1px glass border, and `blur(12px)`. Text is Primary White. Hover state increases the background opacity to 18%.
- **Action Chips:** Small, pill-shaped triggers for voice suggestions. Use a subtle `Aurora Purple` glow on the border.
- **Segmented Lists:** Items are separated by ultra-thin (0.5px) lines at 10% opacity. No containers around list items; they float on the blurred background.
- **Input Fields:** Bottom-border only, or a very subtle glass inset. The focus state is indicated by the bottom border turning into an `Ether Blue` to `Aurora Purple` gradient.
- **Status Indicators:** Use small, high-intensity glowing dots rather than flat icons to indicate connectivity or "AI Thinking" states.