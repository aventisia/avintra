import { renderToStaticMarkup } from "react-dom/server";
import { useForm } from "react-hook-form";
import { RouterProvider, createMemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { Form } from "../form/Form";

const ReadOnlyForm = () => {
  const methods = useForm({ disabled: true });

  return (
    <Form methods={methods} disabled>
      <input />
    </Form>
  );
};

describe("Form", () => {
  it("disables its fields in read mode without making the content inert", () => {
    const router = createMemoryRouter([{ path: "/", element: <ReadOnlyForm /> }]);

    const html = renderToStaticMarkup(<RouterProvider router={router} />);

    expect(html).toContain('<fieldset disabled=""');
    // IMPORTANT NOTE: inert also blocks scrolling and selecting text inside the form.
    expect(html).not.toContain("inert");
  });
});
