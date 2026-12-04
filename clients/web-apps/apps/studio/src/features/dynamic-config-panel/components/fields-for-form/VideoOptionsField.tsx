import { InputField, SelectField } from "@avplatform/ui/form";

/** Duration (optional seconds), aspect ratio and quality for the Video AI node. */
const VideoOptionsField = ({ name }: { name: string }) => {
  return (
    <div className="space-y-3.5">
      <InputField
        fieldSize="sm"
        name={`${name}.duration`}
        type="number"
        label="Duration (seconds)"
        description="Clip length in whole seconds. Leave empty for the model default."
        placeholder="Model default"
        min={1}
      />
      <SelectField
        size="sm"
        name={`${name}.shape`}
        label="Aspect Ratio"
        description="Shape of the generated clip. Models use what they support; otherwise the model default applies."
        selectOptions={[
          { value: "auto", label: "Model default" },
          { value: "landscape", label: "Landscape (16:9)" },
          { value: "portrait", label: "Portrait (9:16)" },
        ]}
      />
      <SelectField
        size="sm"
        name={`${name}.quality`}
        label="Quality"
        description="Detail tier of the generated clip. Models use what they support; otherwise the model default applies."
        selectOptions={[
          { value: "auto", label: "Model default" },
          { value: "720p", label: "HD (720p)" },
          { value: "1080p", label: "Full HD (1080p)" },
        ]}
      />
    </div>
  );
};

export { VideoOptionsField };
