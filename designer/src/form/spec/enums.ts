// 由 tools/extract-assets/extract.cjs 自动生成，不要手改。
// 来源：procedo v8.5.52 admin 产物（模块 780643 / 342914 / 204990 / 830769）。

export const FormControlType = {
  Label: 0,
  Text: 1,
  Textarea: 2,
  Date: 3,
  Number: 4,
  Radio: 5,
  Checkbox: 6,
  Dropdown: 7,
  Logic: 8,
  Attachment: 9,
  Image: 10,
  Location: 11,
  DateRange: 12,
  NumberRange: 13,
  Address: 14,
  Signature: 15,
  Tips: 16,
  Time: 28,
  TimeRange: 18,
  DropdownMulti: 19,
  StaffSelector: 50,
  StaffMultiSelector: 51,
  DepartmentSelector: 60,
  DepartmentMultiSelector: 61,
  StaffDeptMixed: 62,
  ApprovalOpinion: 70,
  AiAssistApproval: 71,
  RelevanceForm: 80,
  RelevanceFormEx: 81,
  RelevanceData: 82,
  Formula: 89,
  ReverseRelevance: 90,
  SequenceNo: 100,
  CreateBy: 101,
  CreateByParentId: 102,
  ModifyBy: 103,
  CreatedTime: 104,
  ModifiedTime: 105,
  OwnerId: 106,
  SystemOther: 107,
  SequenceStatus: 108,
  OwnerParentId: 109,
  Group: 200,
  Sheet: 201,
  Description: 202,
  Title: 203,
  Ocr: 250,
  ElectronicSign: 251,
  AI: 252,
  AIFill: 253,
  Button: 249,
  SheetStatistic: 300,
  Html: 400,
  Tabs: 500,
  TabsPanel: 501,
  DivisionLine: 497,
  FormContainer: 499,
  Url: 17,
  UrlQuery: 22,
  UrgencyLevel: 1000,
  Iframe: 498,
  Phone: 24,
  Rate: 20,
  CustomText: 21,
  Group2: 1201,
} as const;
export type FormControlType = (typeof FormControlType)[keyof typeof FormControlType];

export const DataItemType = {
  ShortText: 0,
  LongText: 1,
  Number: 2,
  Date: 3,
  Logic: 4,
  StaffSingle: 50,
  Attachment: 6,
  ApprovalOpinion: 7,
  Sheet: 8,
  RelevanceForm: 9,
  Address: 10,
  RelevanceFormEx: 11,
  Radio: 12,
  Checkbox: 13,
  Dropdown: 14,
  DropdownMulti: 15,
  RelevanceData: 16,
  StaffMulti: 51,
  DeptSingle: 60,
  DeptMulti: 61,
  StaffDeptMix: 5,
  Time: 28,
  Formula: 100,
  Ocr: 250,
  ElectronicSign: 251,
  AI: 252,
  Url: 17,
  Button: 249,
} as const;
export type DataItemType = (typeof DataItemType)[keyof typeof DataItemType];

export const InputMethod = {
  Boolean: 0,
  String: 1,
  Dropdown: 2,
  Modal: 3,
  Date: 4,
  SelectTree: 5,
  Tree: 6,
  Userpicker: 7,
  Array: 8,
  Logic: 9,
  Checkbox: 10,
  RadioGroup: 11,
  Custom: 12,
  CustomModal: 13,
  Url: 14,
  CheckboxGroup: 15,
} as const;
export type InputMethod = (typeof InputMethod)[keyof typeof InputMethod];

export const SchemaType = {
  Object: "object",
  String: "string",
  Boolean: "boolean",
  Integer: "integer",
  Array: "array",
  Number: "number",
  Logic: "logic",
  Checkbox: "checkbox",
  CheckboxGroup: "CheckboxGroup",
  RadioGroup: "radioGroup",
  Url: "url",
} as const;
export type SchemaType = (typeof SchemaType)[keyof typeof SchemaType];

export const FormFramework = {
  OneRowOneColumn: 1,
  OneRowTwoColumn: 2,
  OneRowThreeColumn: 3,
  OneRowFourColumn: 4,
  Unstable: 5,
} as const;
export type FormFramework = (typeof FormFramework)[keyof typeof FormFramework];

export const DataItemOfFormControlList = [252, 201, 100] as const;
export type DataItemOfFormControlList = (typeof DataItemOfFormControlList)[number];

export const GroupFormControlList = [200] as const;
export type GroupFormControlList = (typeof GroupFormControlList)[number];

export const IsFullRowFormControlList = [203, 70, 9, 10, 200, 201, 2, 14, 90, 500, 15, 497] as const;
export type IsFullRowFormControlList = (typeof IsFullRowFormControlList)[number];

export const IsLayoutFormControlList = [200, 202, 203, 500, 499, 498, 497] as const;
export type IsLayoutFormControlList = (typeof IsLayoutFormControlList)[number];

export const NoFirstCharLowerCaseList = [253] as const;
export type NoFirstCharLowerCaseList = (typeof NoFirstCharLowerCaseList)[number];

export const NoKeyAttributeFormControlList = [500, 203, 200, 202, 90, 499, 250, 252, 251, 498, 497, 249, 253] as const;
export type NoKeyAttributeFormControlList = (typeof NoKeyAttributeFormControlList)[number];

export const NoLabelFormControlList = [500, 203, 200, 202, 499, 498, 497, 249, 70, 71] as const;
export type NoLabelFormControlList = (typeof NoLabelFormControlList)[number];

export const NotDataItemOfFormControlList = [200, 202, 497, 400, 203, 90, 500, 499, 250, 251, 498, 249, 253] as const;
export type NotDataItemOfFormControlList = (typeof NotDataItemOfFormControlList)[number];
