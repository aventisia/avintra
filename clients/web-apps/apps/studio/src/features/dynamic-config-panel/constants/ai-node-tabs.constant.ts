import type { IconTileTone } from "@avplatform/ui/icon-tile";
import {
  BookOpenTextIcon,
  BracketsCurlyIcon,
  BrainIcon,
  ChatTextIcon,
  CpuIcon,
  EarIcon,
  FileAudioIcon,
  type Icon,
  ImageSquareIcon,
  ListChecksIcon,
  PaperclipIcon,
  SlidersHorizontalIcon,
  SpeakerHighIcon,
  TextAaIcon,
  WrenchIcon,
} from "@phosphor-icons/react";

export type AiNodeTabCard = {
  fields: string[];
  Icon: Icon;
  tone: IconTileTone;
  label: string;
  title: string;
  description: string;
};

export type AiNodeTab = {
  Icon: Icon;
  label: string;
  title: string;
  description: string;
  cards: AiNodeTabCard[];
};

/** Tab heading and card layout per AI node, keyed by node name, then by the config field category. */
export const AI_NODE_TABS: Record<string, Record<string, AiNodeTab>> = {
  CreateInferencingAIAgent: {
    Prompt: {
      Icon: ChatTextIcon,
      label: "Prompt",
      title: "What the model is asked to do",
      description:
        "Write the instructions the model runs on. Use {{variables}} for earlier values.",
      cards: [
        {
          fields: ["__Prompt__Inferencing"],
          Icon: ChatTextIcon,
          tone: "primary",
          label: "Asks",
          title: "Prompt",
          description: "Instructions the model follows on every run.",
        },
        {
          fields: ["Files"],
          Icon: PaperclipIcon,
          tone: "sky",
          label: "Reads",
          title: "Files",
          description: "Files the model reads along with the prompt.",
        },
      ],
    },
    Model: {
      Icon: CpuIcon,
      label: "Model",
      title: "Which model answers",
      description: "Pick the provider, the model, and how it responds.",
      cards: [
        {
          fields: ["__ModelConfig__Inferencing"],
          Icon: BrainIcon,
          tone: "primary",
          label: "Thinks",
          title: "Language model",
          description: "Reads the prompt and writes the result.",
        },
      ],
    },
    Context: {
      Icon: BookOpenTextIcon,
      label: "Context",
      title: "What the model can draw on",
      description: "Attach the knowledge and skills the model uses while it answers.",
      cards: [],
    },
    Tools: {
      Icon: WrenchIcon,
      label: "Tools",
      title: "Actions the model can take",
      description:
        "Give the model tools to read or change data in other apps while it answers. Actions run automatically. Works with OpenAI, Anthropic, Google Gemini and OpenRouter models.",
      cards: [],
    },
    Schema: {
      Icon: BracketsCurlyIcon,
      label: "Schema",
      title: "The shape of the answer",
      description: "Force a JSON structure so later nodes can rely on the result.",
      cards: [
        {
          fields: ["useJSONSchema", "SchemaName", "JsonSchema"],
          Icon: BracketsCurlyIcon,
          tone: "teal",
          label: "Returns",
          title: "Structured output",
          description: "The model's answer follows this JSON structure.",
        },
      ],
    },
  },
  CreateSTTAIAgent: {
    Inputs: {
      Icon: FileAudioIcon,
      label: "Inputs",
      title: "The audio to transcribe",
      description: "Point the node at the recording.",
      cards: [
        {
          fields: ["files"],
          Icon: FileAudioIcon,
          tone: "sky",
          label: "Reads",
          title: "Audio file",
          description: "Path or URL of the recording to transcribe.",
        },
      ],
    },
    Models: {
      Icon: CpuIcon,
      label: "Models",
      title: "How the speech is transcribed",
      description: "Pick the provider and the model.",
      cards: [
        {
          fields: ["__ModelConfig__SpeechToText"],
          Icon: EarIcon,
          tone: "primary",
          label: "Hears",
          title: "Speech-to-text model",
          description: "Turns the recording into text.",
        },
      ],
    },
  },
  CreateTTSAIAgent: {
    Inputs: {
      Icon: TextAaIcon,
      label: "Inputs",
      title: "The text to speak",
      description: "Write or insert the words to read aloud.",
      cards: [
        {
          fields: ["InputText"],
          Icon: TextAaIcon,
          tone: "sky",
          label: "Reads",
          title: "Input text",
          description: "The words to turn into speech.",
        },
      ],
    },
    Models: {
      Icon: CpuIcon,
      label: "Models",
      title: "How the text is spoken",
      description: "Pick the provider, the model, and the voice.",
      cards: [
        {
          fields: ["__ModelConfig__TextToSpeech", "__VoiceConfig__TextToSpeech"],
          Icon: SpeakerHighIcon,
          tone: "magenta",
          label: "Speaks",
          title: "Text-to-speech model",
          description: "Reads the text aloud in the voice you pick.",
        },
      ],
    },
  },
  CreateImageAIAgent: {
    Inputs: {
      Icon: ImageSquareIcon,
      label: "Inputs",
      title: "What the node does with images",
      description: "Choose the task, describe it, and set the output.",
      cards: [
        {
          fields: ["Operation"],
          Icon: ListChecksIcon,
          tone: "teal",
          label: "Does",
          title: "Task",
          description: "Create or edit an image, or answer about images in words.",
        },
        {
          fields: ["Prompt"],
          Icon: ChatTextIcon,
          tone: "primary",
          label: "Asks",
          title: "Prompt",
          description: "What to create, edit, or ask.",
        },
        {
          fields: ["ImageSize", "ImageQuality", "ReferenceImages"],
          Icon: SlidersHorizontalIcon,
          tone: "sky",
          label: "Shapes",
          title: "Output and references",
          description: "Size and quality of the result, and the images to start from.",
        },
      ],
    },
    Models: {
      Icon: CpuIcon,
      label: "Models",
      title: "Which model makes the image",
      description: "Pick the provider and the model.",
      cards: [
        {
          fields: ["__ModelConfig__Image"],
          Icon: BrainIcon,
          tone: "primary",
          label: "Makes",
          title: "Image model",
          description: "Creates, edits, or reads the images.",
        },
      ],
    },
  },
};

export const hasAiNodeTabs = (nodeName: string | undefined): boolean =>
  nodeName !== undefined && nodeName in AI_NODE_TABS;
