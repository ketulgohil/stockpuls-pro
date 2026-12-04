# TradingView Style Chart Upgrade Plan

Remaining work for the React chart in `frontend/` at `/chart`.

## Implementation Plan

### Phase 6: Chart alerts

- [x] Add browser notifications and show the browser permission outcome.
- [ ] Connect Telegram through the authenticated server path.

### Phase 7 · Analysis overlays

- [x] Add chart event markers.
- [x] Link risk and reward to paper positions and label the overlay as a simulation.

### Phase 8: Layouts, persistence, and replay

- [ ] Add authenticated server persistence after the application has user identity and authorization.

### Phase 9: Visual polish and accessibility

- [ ] Add accessible labels and `aria-pressed` state updates for tool buttons.
- [ ] Test rotation on a physical device.
- [ ] Verify drawing and alert workflows on narrow touch screens.

## Recommended Delivery Sequence

### V2: advanced analysis workspace

- [ ] Add Telegram alert delivery.

### V3: replay and trading workflow

- [ ] Add authenticated server-side workspace persistence.
- [ ] Add audit history for alerts, drawings, layouts, and trading actions.
