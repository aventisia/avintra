import { Tooltip } from "@avplatform/ui/tooltip";
import {
  FilePdfIcon,
  FileTextIcon,
  type Icon,
  ImageIcon,
  ListNumbersIcon,
  MicrophoneIcon,
  ScanIcon,
  ShapesIcon,
  SpeakerHighIcon,
  TextTIcon,
  VectorThreeIcon,
  VideoCameraIcon,
  WaveformIcon,
} from "@phosphor-icons/react";

const MODALITY_ICONS: Record<string, Icon> = {
  text: TextTIcon,
  image: ImageIcon,
  audio: WaveformIcon,
  video: VideoCameraIcon,
  pdf: FilePdfIcon,
  file: FileTextIcon,
  embeddings: VectorThreeIcon,
  embedding: VectorThreeIcon,
  speech: SpeakerHighIcon,
  transcription: MicrophoneIcon,
  "audio transcription": MicrophoneIcon,
  rerank: ListNumbersIcon,
  ocr: ScanIcon,
};

const getModalityIcon = (modality: string): Icon =>
  MODALITY_ICONS[modality.toLowerCase()] ?? ShapesIcon;

/** One icon per modality, named in a tooltip and for screen readers. */
export const ModelModalityIcons = ({ modalities }: { modalities: string[] }) => (
  <span className="flex flex-wrap items-center gap-1.5 text-ink-2">
    {modalities.map((modality) => {
      const ModalityIcon = getModalityIcon(modality);
      return (
        <Tooltip key={modality} content={modality}>
          <span role="img" aria-label={modality} className="inline-flex">
            <ModalityIcon className="size-4" />
          </span>
        </Tooltip>
      );
    })}
  </span>
);
