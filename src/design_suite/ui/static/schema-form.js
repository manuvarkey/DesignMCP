// Render schema-backed fields while leaving omitted values for the Python model to default.
export function node(tag, {className = "", text = ""} = {}) {
  const element = document.createElement(tag);
  element.className = className;
  element.textContent = text;
  return element;
}

export function action(text, handler) {
  const button = node("button", {className: "small-button", text});
  button.type = "button";
  button.addEventListener("click", handler);
  return button;
}

export function isRecord(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

export function fieldName(key) {
  return key.replace(/_/g, " ").replace(/^./, letter => letter.toUpperCase()).replace(/\bups\b/gi, "UPS");
}

export function uniqueId() {
  return [...crypto.getRandomValues(new Uint8Array(16))]
    .map(value => value.toString(16).padStart(2, "0")).join("");
}

function pathFor(element, path) {
  element.dataset.path = JSON.stringify(path);
}

function withProperty(record, key, value) {
  const next = {...record};
  delete next[key];
  if (value !== undefined) {
    return {...next, [key]: value};
  }
  return next;
}

function option(value, label) {
  const item = node("option", {text: label});
  item.value = value;
  return item;
}

export function createSchemaForm(root, getInputs, setInputs, {
  presentation = {}, convert, renderSource, remapRows, hasSharedValue, clearSources,
} = {}) {
  let nextId = 0;
  const scope = uniqueId();
  const hints = path => presentation[path.slice(1).map(part => typeof part === "number" ? "*" : part).join(".")]
    ?? presentation[path.slice(1).map((part, index, parts) =>
      typeof part === "number" || parts[index - 1] === "zones" ? "*" : part).join(".")] ?? {};

  function resolve(schema) {
    if (schema.$ref?.startsWith("#/")) {
      const target = schema.$ref.slice(2).split("/").reduce(
        (value, key) => value?.[key.replace(/~1/g, "/").replace(/~0/g, "~")],
        root,
      );
      if (target) {
        const {$ref, ...local} = schema;
        return {...target, ...local};
      }
    }
    return schema;
  }

  function describe(raw) {
    const schema = resolve(raw);
    const branches = schema.anyOf ?? schema.oneOf ?? [];
    const nonNull = branches.filter(branch => branch.type !== "null");
    if (branches.length > 1 && nonNull.length === 1) {
      const {anyOf, oneOf, ...local} = schema;
      return {...resolve(nonNull[0]), ...local, nullable: true};
    }
    return schema;
  }

  function quantity(schema) {
    const keys = Object.keys(schema.properties ?? {});
    return schema.type === "object" && keys.length === 2
      && schema.required?.includes("value") && schema.required?.includes("unit")
      && schema.properties.value?.type === "number" && schema.properties.unit?.type === "string";
  }

  function collection(schema) {
    return (schema.type === "object" && !quantity(schema)) || schema.type === "array";
  }

  function seed(schema) {
    const spec = describe(schema);
    if (Array.isArray(spec.default) || isRecord(spec.default)) return structuredClone(spec.default);
    if (spec.default !== null && spec.default !== undefined) return spec.default;
    if (spec.type === "object") return {};
    if (spec.type === "array") return [];
    if (spec.type === "boolean") return false;
    return undefined;
  }

  function hint(text) {
    return node("p", {className: "field-description", text});
  }

  function objectFields(schema, path, get, set) {
    const fields = node("div", {className: "grouping"});
    const optional = node("details", {className: "group optional-fields"});
    const body = node("div", {className: "group-body grouping"});
    optional.append(node("summary", {text: "Optional settings"}), body);
    const properties = Object.entries(schema.properties ?? {});
    properties.sort(([a], [b]) => (hints([...path, a]).order ?? 0) - (hints([...path, b]).order ?? 0));
    for (const [key, spec] of properties) {
      const fieldPath = [...path, key];
      const config = hints(fieldPath);
      const required = schema.required?.includes(key);
      const target = path.length === 1 && !required && !config.open ? body : fields;
      target.append(field(
        spec, config.label ?? fieldName(key), fieldPath,
        () => get()?.[key], value => set(withProperty(get(), key, value)),
        required,
      ));
    }
    if (body.childElementCount) fields.append(optional);
    if (schema.additionalProperties && typeof schema.additionalProperties === "object") {
      fields.append(mapEntries(schema, path, get, set));
    } else if (schema.additionalProperties === true || !schema.properties) {
      fields.append(mapEntries(schema, path, get, set));
    }
    return fields;
  }

  function mapEntries(schema, path, get, set) {
    const itemSchema = typeof schema.additionalProperties === "object" ? schema.additionalProperties : {};
    const fixedKeys = new Set(Object.keys(schema.properties ?? {}));
    const container = node("div", {className: "row-list"});
    const keysFrom = hints(path).keys_from;
    const sourceKeys = () => {
      const rows = getInputs()?.[keysFrom];
      return Array.isArray(rows) ? [...new Set(rows.map(item => item?.name).filter(Boolean))] : [];
    };

    function render(focusKey) {
      container.replaceChildren();
      for (const key of Object.keys(get() ?? {}).filter(name => !fixedKeys.has(name))) {
        const entry = node("div", {className: "entry"});
        const header = node("div", {className: "entry-top"});
        const keyInput = node(keysFrom ? "select" : "input");
        if (keysFrom) {
          const available = sourceKeys();
          const candidates = available.filter(name => name === key || !Object.hasOwn(get(), name));
          if (!candidates.includes(key)) keyInput.append(option(key, `${key} (missing)`));
          for (const candidate of candidates) keyInput.append(option(candidate, candidate));
          keyInput.addEventListener("focus", () => {
            for (const candidate of sourceKeys().filter(name => !Object.hasOwn(get(), name))) {
              if (![...keyInput.options].some(item => item.value === candidate)) keyInput.append(option(candidate, candidate));
            }
          });
        }
        keyInput.value = key;
        keyInput.setAttribute("aria-label", "Entry key");
        keyInput.addEventListener("input", () => keyInput.setCustomValidity(""));
        keyInput.addEventListener("change", () => {
          const next = keyInput.value;
          if (next === key) return;
          if (!next.trim() || Object.hasOwn(get(), next) || fixedKeys.has(next)) {
            keyInput.setCustomValidity("Enter a non-empty, unique entry key.");
            keyInput.reportValidity();
            return;
          }
          set(withProperty(withProperty(get(), key, undefined), next, get()[key]));
          render(next);
        });
        header.append(keyInput, action("Remove", () => {
          set(withProperty(get(), key, undefined));
          render();
        }));
        entry.append(header, field(itemSchema, key, [...path, key], () => get()?.[key],
          value => set(withProperty(get(), key, value ?? null)), true));
        container.append(entry);
        if (focusKey === key) keyInput.focus();
      }
      const add = action("+ Add entry", () => {
        let index = 1;
        while (Object.hasOwn(get() ?? {}, `entry_${index}`) || fixedKeys.has(`entry_${index}`)) index += 1;
        const key = keysFrom ? sourceKeys().find(name => !Object.hasOwn(get() ?? {}, name)) : `entry_${index}`;
        if (!key) {
          note.textContent = `Add a named ${keysFrom === "lines" ? "incoming line" : "zone"} to use here.`;
          return;
        }
        set({...get(), [key]: seed(itemSchema) ?? null});
        render(key);
      });
      const note = node("p", {className: "quiet"});
      note.setAttribute("role", "status");
      container.append(add, note);
    }
    render();
    return container;
  }

  function arrayEntries(schema, path, get, set) {
    const itemSchema = schema.items ?? {};
    const container = node("div", {className: "row-list"});
    const itemLabel = hints(path).item ?? "item";
    const collectionId = `${scope}-${nextId++}`;

    function complete(raw, value, valuePath) {
      const spec = describe(raw);
      if (hasSharedValue?.(valuePath)) return true;
      if (value === undefined) return false;
      if (value === null) return Boolean(spec.nullable);
      if (spec.type === "object") return isRecord(value) && (spec.required ?? []).every(
        key => complete(spec.properties[key], value[key], [...valuePath, key]),
      );
      if (spec.type === "array") return Array.isArray(value) && value.length >= (spec.minItems ?? 0)
        && value.every((item, index) => complete(spec.items ?? {}, item, [...valuePath, index]));
      return value !== "";
    }

    function render(focusIndex) {
      container.replaceChildren();
      const values = Array.isArray(get()) ? get() : [];
      const commit = (next, oldIndices, focus) => {
        remapRows?.(path, oldIndices);
        set(next);
        render(focus);
      };
      const indices = values.map((_, index) => index);
      for (const [index, item] of values.entries()) {
        const entry = node("details", {className: "entry row-entry"});
        entry.name = collectionId;
        entry.open = index === focusIndex;
        const summary = node("summary");
        const title = node("strong");
        const status = node("span", {className: "quiet"});
        const refresh = value => {
          title.textContent = typeof value?.name === "string" && value.name ? value.name : `${fieldName(itemLabel)} ${index + 1}`;
          status.textContent = complete(itemSchema, value, [...path, index]) ? "Required fields entered" : "Needs input";
        };
        refresh(item);
        summary.append(title, status);
        const header = node("div", {className: "actions entry-actions"});
        const move = offset => {
          const order = [...indices];
          [order[index], order[index + offset]] = [order[index + offset], order[index]];
          commit(order.map(position => get()[position]), order, index + offset);
        };
        const up = action("Move up", () => move(-1));
        const down = action("Move down", () => move(1));
        up.disabled = index === 0;
        down.disabled = index === values.length - 1;
        const copy = action("Duplicate", () => {
          const duplicate = structuredClone(get()[index]);
          if (typeof duplicate?.name === "string") {
            const names = new Set(get().map(value => value?.name));
            const base = duplicate.name;
            let number = 1;
            do { duplicate.name = `${base} (copy${number === 1 ? "" : ` ${number}`})`; number += 1; }
            while (names.has(duplicate.name));
          }
          commit([...get(), duplicate], [...indices, index], values.length);
        });
        copy.disabled = Number.isFinite(schema.maxItems) && values.length >= schema.maxItems;
        header.append(up, down, copy, action("Remove", () => {
          const order = indices.filter(position => position !== index);
          commit(order.map(position => get()[position]), order, Math.min(index, order.length - 1));
        }));
        const editor = field(itemSchema, fieldName(itemLabel), [...path, index], () => get()[index], value => {
          const next = [...get()];
          next[index] = value;
          set(next);
          refresh(value);
        }, true, {open: true, inline: true});
        entry.append(summary, header, editor);
        entry.addEventListener("shared-input-change", () => refresh(get()[index]));
        container.append(entry);
        if (index === focusIndex) editor.querySelector("input, select, textarea, summary")?.focus();
      }
      const add = action(`+ Add ${itemLabel}`, () => {
        set([...(get() ?? []), seed(itemSchema) ?? null]);
        render(values.length);
      });
      add.disabled = Number.isFinite(schema.maxItems) && values.length >= schema.maxItems;
      container.append(add);
    }
    render();
    return container;
  }

  function quantityControl(schema, name, path, get, set, id) {
    const row = node("div", {className: "quantity"});
    const amount = node("input");
    amount.type = "number";
    amount.step = "any";
    amount.id = id;
    amount.placeholder = "Value";
    const current = isRecord(get()) ? get() : {};
    amount.value = current.value ?? "";
    pathFor(amount, [...path, "value"]);
    const standardUnits = schema.units ?? [];
    const unitText = node("input");
    unitText.type = "text";
    unitText.placeholder = "Unit";
    unitText.value = current.unit ?? "";
    unitText.setAttribute("aria-label", `${name} unit`);
    pathFor(unitText, [...path, "unit"]);

    const update = () => {
      const unit = unitText.value.trim();
      const value = amount.valueAsNumber;
      const next = {};
      if (Number.isFinite(value)) next.value = value;
      if (unit) next.unit = unit;
      set(Object.keys(next).length ? next : undefined);
    };

    const message = node("p", {className: "unit-message", text: ""});
    message.setAttribute("aria-live", "polite");
    const showUnitError = error => {
      message.textContent = error?.message ?? "";
      unitText.setCustomValidity(message.textContent);
      if (error) unitText.setAttribute("aria-invalid", "true");
      else unitText.removeAttribute("aria-invalid");
    };
    row.append(amount);
    if (standardUnits.length) {
      const select = node("select");
      select.setAttribute("aria-label", `${name} unit choice`);
      pathFor(select, [...path, "unit"]);
      select.append(option("", "Choose unit"));
      for (const [index, unit] of standardUnits.entries()) select.append(option(String(index + 1), unit));
      select.append(option("custom", "Other unit…"));
      const match = standardUnits.indexOf(current.unit);
      select.value = match >= 0 ? String(match + 1) : current.unit ? "custom" : "";
      unitText.hidden = select.value !== "custom";
      unitText.classList.add("custom-unit");
      select.addEventListener("change", async () => {
        const previous = unitText.value;
        const isCustom = select.value === "custom";
        const destination = standardUnits[Number(select.value) - 1] ?? "";
        showUnitError();
        if (destination && previous && Number.isFinite(amount.valueAsNumber) && convert) {
          select.disabled = amount.disabled = true;
          try {
            const result = await convert({value: amount.valueAsNumber, unit: previous}, destination);
            if (!row.isConnected) return;
            amount.value = result.value;
          } catch (error) {
            const previousIndex = standardUnits.indexOf(previous);
            select.value = previousIndex < 0 ? "custom" : String(previousIndex + 1);
            showUnitError(error);
            return;
          } finally {
            select.disabled = amount.disabled = false;
          }
        }
        unitText.hidden = !isCustom;
        unitText.value = isCustom ? previous : destination;
        update();
        if (isCustom) unitText.focus();
      });
      row.append(select);
    }
    row.append(unitText, message);
    amount.addEventListener("input", update);
    unitText.addEventListener("input", () => { showUnitError(); update(); });
    unitText.addEventListener("blur", async () => {
      const unit = unitText.value.trim();
      if (!unit || !convert) return;
      try {
        await convert({value: 1, unit}, standardUnits[0] ?? unit);
      } catch (error) {
        if (unit === unitText.value.trim()) showUnitError(error);
      }
    });
    return row;
  }

  function primitive(schema, get, set) {
    const current = get();
    if (schema.enum) {
      const select = node("select");
      select.append(option("", schema.default === undefined ? "Choose…" : `Default · ${schema.default}`));
      for (const [index, allowed] of schema.enum.entries()) select.append(option(String(index), String(allowed)));
      const selected = schema.enum.indexOf(current);
      select.value = selected >= 0 ? String(selected) : "";
      select.addEventListener("change", () => set(select.value === "" ? undefined : schema.enum[Number(select.value)]));
      return select;
    }
    if (!["number", "integer", "boolean", "string"].includes(schema.type)) {
      const json = node("textarea");
      json.rows = 2;
      json.placeholder = "JSON value";
      json.value = current === undefined ? "" : JSON.stringify(current);
      json.addEventListener("input", () => {
        try {
          set(json.value.trim() ? JSON.parse(json.value) : undefined);
          json.setCustomValidity("");
        } catch {
          json.setCustomValidity("Enter a valid JSON value.");
        }
      });
      return json;
    }
    const input = node("input");
    if (schema.type === "boolean") {
      input.type = "checkbox";
      input.checked = current ?? schema.default ?? false;
      input.addEventListener("change", () => set(input.checked));
    } else if (schema.type === "number" || schema.type === "integer") {
      input.type = "number";
      input.step = schema.type === "integer" ? "1" : "any";
      if (schema.minimum !== undefined) input.min = schema.minimum;
      if (schema.maximum !== undefined) input.max = schema.maximum;
      input.value = current ?? "";
      input.addEventListener("input", () => set(input.value === "" ? undefined : input.valueAsNumber));
    } else {
      input.type = "text";
      input.value = current ?? "";
      input.addEventListener("input", () => set(input.value || undefined));
    }
    if (schema.default !== undefined && schema.default !== null) input.placeholder = `Default · ${schema.default}`;
    return input;
  }

  function field(raw, name, path, get, set, required = false, options = {}) {
    const schema = describe(raw);
    const wrapper = node("div", {className: "field"});
    const id = `control-${scope}-${nextId++}`;
    pathFor(wrapper, path);

    function render(open) {
      wrapper.replaceChildren();
      const explicitNull = schema.nullable && get() === null;
      if (collection(schema)) {
        const group = node(options.inline ? "div" : "details", {className: options.inline ? "" : "group"});
        group.open = open ?? hints(path).open ?? (path.length === 2 && (required || get() !== undefined));
        const summary = node("summary", {text: name});
        if (required) summary.append(node("span", {className: "required", text: " · required"}));
        const body = node("fieldset", {className: "group-body"});
        body.append(node("legend", {className: "visually-hidden", text: name}));
        if (!options.inline) group.append(summary);
        group.append(body);
        if (schema.description) body.append(hint(schema.description));
        const switches = switchesFor(() => render(true));
        if (switches.childElementCount) body.append(switches);
        if (!explicitNull && (required || get() !== undefined || schema.type === "array")) {
          const editor = schema.type === "array" ? arrayEntries : objectFields;
          body.append(editor(schema, path, get, set));
        }
        wrapper.append(group);
        return;
      }

      wrapper.classList.add("field-leaf");
      const header = node("div", {className: "field-top"});
      const label = node(explicitNull ? "span" : "label", {className: "field-label", text: name});
      label.htmlFor = id;
      header.append(label);
      if (required) header.append(node("span", {className: "required", text: "required"}));
      const switches = switchesFor(() => render());
      if (switches.childElementCount) header.append(switches);
      wrapper.append(header);
      if (schema.description) wrapper.append(hint(schema.description));
      if (!explicitNull) {
        const control = quantity(schema) ? quantityControl(schema, name, path, get, set, id) : primitive(schema, get, set);
        if (!quantity(schema)) {
          control.id = id;
          if (required) control.setAttribute("aria-required", "true");
        }
        const source = renderSource?.(path, () => {
          render();
          wrapper.dispatchEvent(new Event("shared-input-change", {bubbles: true}));
        });
        control.hidden = Boolean(source?.linked);
        wrapper.append(control);
        if (source) wrapper.append(source.element);
      }
    }

    function switchesFor(refresh) {
      const switches = node("div", {className: "group-controls"});
      const update = value => {
        if (collection(schema) && value == null) clearSources?.(path);
        set(value);
        refresh();
      };
      if (schema.nullable && get() === null) {
        switches.append(node("span", {className: "quiet", text: "Null"}));
        switches.append(action("Set value", () => update(schema.type === "object" ? {} : undefined)));
        if (!required) switches.append(action("Omit", () => update(undefined)));
      } else {
        if (schema.nullable) switches.append(action("Set null", () => update(null)));
        if (!required && collection(schema)) {
          if (get() !== undefined) switches.append(action("Omit", () => update(undefined)));
          else if (schema.type === "object") switches.append(action("Set fields", () => update({})));
        } else if (!required && schema.type === "boolean" && get() !== undefined) {
          switches.append(action("Omit", () => update(undefined)));
        }
      }
      return switches;
    }

    render(options.open);
    return wrapper;
  }

  return objectFields(describe(root), ["inputs"], getInputs, setInputs);
}
