import { useRef, useState } from "react";
import { createPortal } from "react-dom";

export function FloatingHelp({ children, label = "Пояснение расчёта" }) {
  const anchorRef = useRef(null);
  const [position, setPosition] = useState(null);
  const open = () => {
    const bounds = anchorRef.current?.getBoundingClientRect();
    if (!bounds) return;
    const width = Math.min(310, window.innerWidth - 24);
    const left = Math.max(12, Math.min(bounds.left + bounds.width / 2 - width / 2, window.innerWidth - width - 12));
    const above = bounds.top > 180;
    setPosition({ left, width, top: above ? bounds.top - 10 : bounds.bottom + 10, above });
  };
  const close = () => setPosition(null);
  return <><span ref={anchorRef} className="seo-floating-help" tabIndex={0} role="button" aria-label={label} onClick={(event) => event.stopPropagation()} onMouseEnter={open} onMouseLeave={close} onFocus={open} onBlur={close}>i</span>{position && createPortal(<span className={`seo-floating-help-tooltip${position.above ? " is-above" : ""}`} role="tooltip" style={{ left:position.left, top:position.top, width:position.width }}>{children}</span>, document.body)}</>;
}
