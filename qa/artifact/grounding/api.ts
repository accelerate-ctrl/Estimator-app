export const SERVER = "x";
const items = [
 { si_id: "SI-FSC-053", template_name: "A", platform_name: "FSC", group_name: "g", role_name: "Consultant", level_1_hours: 16, level_2_hours: 24, level_3_hours: 32, estimating_factor: "Fixed Estimate" },
 { si_id: "SI-MS-001", template_name: "B", platform_name: "MuleSoft", group_name: "g", role_name: "Developer", level_1_hours: 20, level_2_hours: 40, level_3_hours: 60, estimating_factor: "# of Integrations" },
 { si_id: "SI-DC-037", template_name: "C", platform_name: "Data Cloud", group_name: "g", role_name: "Developer", level_1_hours: 8, level_2_hours: 12, level_3_hours: 20, estimating_factor: null },
];
export const getMcp = () => ({ callTool: async (_s: string, _t: string, a: any) => ({ payload: { total: 3, items: a.offset === 0 ? items : [] } }) });
