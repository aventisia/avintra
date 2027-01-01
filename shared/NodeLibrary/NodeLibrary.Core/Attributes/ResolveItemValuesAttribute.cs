namespace NodeLibrary.Attributes;

/// <summary>
/// For a list of name and value rows: resolves the placeholders in each row's value, keeping its type.
/// </summary>
[AttributeUsage(AttributeTargets.Property)]
public class ResolveItemValuesAttribute : Attribute { }
