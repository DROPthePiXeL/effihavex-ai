# Panel accessibility

The target is WCAG 2.2 AA. Controls use native button, select and input elements with text labels. Current views are marked with `aria-current`, icons paired with text are hidden from assistive technology and messages use a live status region. Keyboard focus has an outline, interactive controls have a 44 CSS-pixel minimum height and the panel adds no motion effects.

Measured provenance and readiness include text as well as color. The high-contrast theme is a browser-local setting. The Home Assistant theme follows host tokens, whose contrast depends on the selected host theme.

The frontend tests verify the default palette and selected contrast pairs. A Chromium fixture covers the desktop view, the mobile layout at 320 CSS pixels and focus on the change preview. A complete screen-reader review and WCAG conformance audit remain pending. [Frontend verification](../development/FRONTEND_DEVELOPMENT.md).
