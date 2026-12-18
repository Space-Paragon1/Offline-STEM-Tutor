import { forwardRef, KeyboardEvent } from "react";

type Props = {
  value: string;
  onChange: (v: string) => void;
  onSend: () => void;
  onStop: () => void;
  streaming: boolean;
  placeholder: string;
};

export const Composer = forwardRef<HTMLTextAreaElement, Props>(function Composer(
  { value, onChange, onSend, onStop, streaming, placeholder },
  ref,
) {
  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      if (!streaming) onSend();
    }
  }

  return (
    <div className="composer">
      <textarea
        ref={ref}
        className="textarea"
        aria-label="Your question"
        placeholder={placeholder}
        value={value}
        rows={2}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={onKeyDown}
      />
      {streaming ? (
        <button className="button stop" onClick={onStop} title="Stop (Esc)">
          Stop
        </button>
      ) : (
        <button className="button primary" onClick={onSend} disabled={!value.trim()}>
          Send
        </button>
      )}
    </div>
  );
});
