import { useEffect, useRef, useState } from "react";
import { Alert, Button, Modal } from "./ui";

/** Takes a photo with the device camera (desktop or phone browser). */
export function CameraCapture({ open, onClose, onCapture }: { open: boolean; onClose: () => void; onCapture: (f: File) => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setError(null);
    (async () => {
      try {
        stream.current = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: { ideal: "environment" }, width: { ideal: 2560 }, height: { ideal: 1440 } },
          audio: false,
        });
        if (video.current) {
          video.current.srcObject = stream.current;
          await video.current.play();
        }
      } catch {
        setError("Could not open the camera. Allow camera access in your browser, or use Upload instead.");
      }
    })();
    return () => {
      stream.current?.getTracks().forEach((t) => t.stop());
      stream.current = null;
    };
  }, [open]);

  const snap = () => {
    const v = video.current;
    if (!v || !v.videoWidth) return;
    const canvas = document.createElement("canvas");
    canvas.width = v.videoWidth;
    canvas.height = v.videoHeight;
    canvas.getContext("2d")!.drawImage(v, 0, 0);
    canvas.toBlob(
      (blob) => {
        if (blob) onCapture(new File([blob], `photo-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-")}.jpg`, { type: "image/jpeg" }));
        onClose();
      },
      "image/jpeg",
      0.92,
    );
  };

  return (
    <Modal open={open} onClose={onClose} title="Take photo" wide>
      {error ? (
        <Alert>{error}</Alert>
      ) : (
        <div className="space-y-3">
          <video ref={video} playsInline muted className="max-h-[60vh] w-full rounded-lg bg-black object-contain" />
          <p className="text-xs text-slate-500">Hold the page flat, fill the frame, and avoid shadows for the best text reading.</p>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={onClose}>
              Cancel
            </Button>
            <Button onClick={snap}>Capture</Button>
          </div>
        </div>
      )}
    </Modal>
  );
}
