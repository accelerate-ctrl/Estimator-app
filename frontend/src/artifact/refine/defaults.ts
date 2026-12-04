// A copy of the seed rule set and rate card (handoff_v2/tests/v2_seed_expected.json), used only when the live
// ones cannot be read (they are an Administrator's to read). Refinements start from these and may change them.
export const DEFAULT_RULES: { params: any; rates: Record<string, { bill: number; cost: number }> } = {
 "params": {
  "schema": 1,
  "time": {
   "hoursPerFteWeek": 40,
   "sprintLengthWeeks": 2
  },
  "rounding": {
   "step": 5,
   "min": 5,
   "max": 40
  },
  "buildRoles": {
   "postBuildPct": 0.5
  },
  "ratioRoles": {
   "businessAnalystPct": 0.25,
   "projectManagerPct": 0.25,
   "solutionArchitectPct": 0.25,
   "solutionArchitectMinPlatformHours": 80,
   "offshoreQaPct": 0.25,
   "dataArchitectMulesoftPct": 0.25,
   "changeManagementPct": 1,
   "bands": [
    10,
    20,
    40
   ]
  },
  "fixedRoles": {
   "principalLowHrsPerWeek": 5,
   "technicalDirectorLowHrsPerWeek": 0,
   "mediumHrsPerWeek": 5,
   "highHrsPerWeek": 10
  },
  "scopedRoles": {
   "dataArchitectAssessmentHrsPerWeek": 20
  },
  "size": {
   "smallBelowHours": 400,
   "mediumUpToHours": 1200
  },
  "contingencyPct": {
   "Low": 0,
   "Medium": 0.05,
   "High": 0.1
  },
  "phases": {
   "preKickoffWeeks": 1,
   "preKickoffWeeksNewLogoHigh": 2,
   "discoveryMinWeeks": 2,
   "sprint0Threshold": 6,
   "sprint0Weeks": 1,
   "sprint0WeeksLarge": 2,
   "uatExtraWeeksHigh": 1,
   "trainingSmallMaxSprints": 3,
   "trainingSmallWeeks": 1,
   "trainingLargeMinSprints": 8,
   "trainingLargeWeeks": 3,
   "trainingMidWeeks": 2,
   "goLiveWeeks": 1,
   "postGoLiveWeeks": 2
  },
  "scopeRoleLabels": {
   "developer": "Developer",
   "consultant": "Consultant",
   "changeManagement": "Change Management Consultant",
   "dataArchitect": "Data Architect"
  },
  "platformLabels": {
   "mulesoft": "MuleSoft"
  },
  "builderLadder": [
   {
    "builders": 1,
    "minSprints": 0,
    "maxSprints": 4
   },
   {
    "builders": 2,
    "minSprints": 3,
    "maxSprints": 6
   },
   {
    "builders": 3,
    "minSprints": 6,
    "maxSprints": null
   }
  ],
  "locationMap": {
   "Onshore": {
    "developerLane": "Developer",
    "consultantLane": "Consultant"
   },
   "Nearshore": {
    "developerLane": "Nearshore Developer",
    "consultantLane": "Nearshore Config Specialist"
   },
   "Offshore": {
    "developerLane": "Offshore Developer",
    "consultantLane": "Offshore Developer"
   }
  },
  "staffing": {
   "roleNames": {
    "principal": "Principal Consultant",
    "technicalDirector": "Technical Director",
    "projectManager": "Project Manager",
    "businessAnalyst": "Business Analyst Consultant",
    "solutionArchitect": "Solution Architect",
    "offshoreQa": "Offshore QA Engineer",
    "dataArchitect": "Data Architect",
    "changeManagement": "Change Management Consultant"
   },
   "pricedAs": {
    "Business Analyst Consultant": "Consultant"
   }
  },
  "platforms": {
   "canonical": [
    "Agentforce",
    "Change Management",
    "Data Cloud",
    "Data Migration",
    "Experience Cloud",
    "Financial Services Cloud",
    "Marketing Cloud",
    "Marketing Cloud Next",
    "MuleSoft",
    "Salesforce Personalization"
   ],
   "aliases": {
    "agf": "Agentforce",
    "anypoint": "MuleSoft",
    "anypoint platform": "MuleSoft",
    "chm": "Change Management",
    "dc": "Data Cloud",
    "dmg": "Data Migration",
    "exp": "Experience Cloud",
    "fsc": "Financial Services Cloud",
    "mc": "Marketing Cloud",
    "mcn": "Marketing Cloud Next",
    "ms": "MuleSoft",
    "mule": "MuleSoft",
    "mule soft": "MuleSoft",
    "mulesoft": "MuleSoft",
    "mulesoft anypoint": "MuleSoft",
    "mulesoft anypoint platform": "MuleSoft",
    "pers": "Salesforce Personalization",
    "plt-ms": "MuleSoft"
   }
  }
 },
 "rates": {
  "Associate Software Engineer (Twilio EMEA)": {
   "bill": 50.0,
   "cost": 14.0
  },
  "Change Management Consultant": {
   "bill": 225.0,
   "cost": 170.0
  },
  "Consultant": {
   "bill": 230.0,
   "cost": 80.0
  },
  "Data Architect": {
   "bill": 275.0,
   "cost": 105.0
  },
  "Data Engineer": {
   "bill": 230.0,
   "cost": 90.0
  },
  "Delivery Director": {
   "bill": 295.0,
   "cost": 116.0
  },
  "Developer": {
   "bill": 230.0,
   "cost": 95.0
  },
  "Engagement Lead": {
   "bill": 240.0,
   "cost": 64.0
  },
  "Lead Data Engineer": {
   "bill": 270.0,
   "cost": 108.0
  },
  "Lead Software Engineer": {
   "bill": 275.0,
   "cost": 96.0
  },
  "Lead Software Engineer (Twilio EMEA)": {
   "bill": 200.0,
   "cost": 76.0
  },
  "Nearshore Config Specialist": {
   "bill": 145.0,
   "cost": 40.0
  },
  "Nearshore Data Architect": {
   "bill": 150.0,
   "cost": 60.0
  },
  "Nearshore Data Engineer": {
   "bill": 140.0,
   "cost": 55.0
  },
  "Nearshore Developer": {
   "bill": 145.0,
   "cost": 50.0
  },
  "Nearshore QA Engineer": {
   "bill": 145.0,
   "cost": 40.0
  },
  "Offshore Developer": {
   "bill": 90.0,
   "cost": 30.0
  },
  "Offshore PM": {
   "bill": 90.0,
   "cost": 30.0
  },
  "Offshore QA Engineer": {
   "bill": 85.0,
   "cost": 30.0
  },
  "Platform Engineer": {
   "bill": 225.0,
   "cost": 90.0
  },
  "Principal Architect (T)": {
   "bill": 275.0,
   "cost": 110.0
  },
  "Principal Consultant": {
   "bill": 280.0,
   "cost": 123.0
  },
  "Product Manager (Twilio EMEA)": {
   "bill": 200.0,
   "cost": 75.0
  },
  "Project Manager": {
   "bill": 255.0,
   "cost": 90.0
  },
  "Software Engineer": {
   "bill": 220.0,
   "cost": 85.0
  },
  "Software Engineer (Twilio EMEA)": {
   "bill": 110.0,
   "cost": 36.0
  },
  "Solution Architect": {
   "bill": 275.0,
   "cost": 105.0
  },
  "Sr Data Engineer": {
   "bill": 250.0,
   "cost": 76.0
  },
  "Sr Software Engineer": {
   "bill": 250.0,
   "cost": 70.0
  },
  "Sr Software Engineer (Twilio EMEA)": {
   "bill": 150.0,
   "cost": 54.0
  },
  "Technical Architect": {
   "bill": 285.0,
   "cost": 125.0
  },
  "Technical Director": {
   "bill": 295.0,
   "cost": 130.0
  },
  "UI/UX Designer": {
   "bill": 250.0,
   "cost": 100.0
  },
  "UX Strategist": {
   "bill": 250.0,
   "cost": 80.0
  }
 }
};
