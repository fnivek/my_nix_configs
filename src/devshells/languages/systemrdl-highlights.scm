; Helix highlight queries for tree-sitter-systemrdl
; Helix precedence: LATER patterns win (generic first, specific last),
; matching the convention in helix's own runtime/queries/*.

; --- generic catch-all (lowest priority, must be first) ---
(id) @variable

; --- punctuation / operators ---
[ "{" "}" "[" "]" "(" ")" ] @punctuation.bracket
[ ";" "," "." ] @punctuation.delimiter
[ "=" "->" "+=" "%=" "@" ] @operator
(binary_operator) @operator
(unary_operator) @operator

; --- literals ---
(comment) @comment
(string_literal) @string
(number) @constant.numeric
(boolean_literal) @constant.builtin.boolean
(accesstype_literal) @constant.builtin
(onreadtype_literal) @constant.builtin
(onwritetype_literal) @constant.builtin
(addressingtype_literal) @constant.builtin
(precedencetype_literal) @constant.builtin

; --- keywords ---
[
  "enum" "struct" "constraint" "property"
  "default" "abstract" "alias" "external" "internal"
] @keyword
(component_primary_type) @keyword.storage.type
(component_inst_type) @keyword.storage.modifier
(basic_data_type) @type.builtin

; --- names: instances, members, params, enum members ---
(component_inst id: (id) @variable)
(component_inst_alias (id) @variable)
(instance_ref_element (id) @variable.other.member)
(param_def_elem (id) @variable.parameter)
(param_elem (id) @variable.parameter)
(enum_entry (id) @constant)

; --- property names (both keyword and user-defined id forms) ---
(prop_keyword) @attribute
(prop_mod) @attribute
(prop_assignment_lhs (id) @attribute)
(prop_ref (id) @attribute)

; --- types (highest priority, last) ---
(component_named_def id: (id) @type)
(enum_def (id) @type.enum)
(explicit_component_inst id: (id) @type)
