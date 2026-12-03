/** Where a menu should open, and which button to give focus back to afterwards. */
export interface MenuPoint {
  x: number;
  y: number;
  trigger: HTMLElement | null;
}

/** Width the context menus assume before they are measured. */
export const MENU_WIDTH = 210;

/** Opens just under a button, with focus going back to it. */
export function pointBelow(button: HTMLElement | null): MenuPoint {
  const box = button?.getBoundingClientRect();
  return { x: box?.left ?? 0, y: box?.bottom ?? 0, trigger: button };
}

/** Opens where the pointer is, with focus going back to the button. */
export function pointAt(event: MouseEvent, button: HTMLElement | null): MenuPoint {
  return { x: event.clientX, y: event.clientY, trigger: button };
}

/** Keyboard context-menu requests anchor to the focused card. */
export function pointFromContext(event: MouseEvent): MenuPoint {
  const trigger = event.currentTarget as HTMLElement;
  return event.clientX || event.clientY || event.button === 2 ? pointAt(event, trigger) : pointBelow(trigger);
}
