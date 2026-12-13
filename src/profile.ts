export const topics = [
  {id:"active", label:"主动学习", description:"选样策略、批量查询、实际标注成本"},
  {id:"openworld", label:"开放世界", description:"开集主动学习、未知类发现与拒识"},
  {id:"noise", label:"噪声与弱监督", description:"错标复核、伪标签筛选与鲁棒训练"},
  {id:"federated", label:"联邦主动学习", description:"客户端选样、类别偏差与预算分配"},
  {id:"foundation", label:"大模型辅助标注", description:"人机协作、标签质量与数据筛选"},
  {id:"uncertainty", label:"不确定性与校准", description:"认知不确定性、选择性预测与校准"}
] as const;
export const researchProfile = {
  owner:"宗辰辰",
  focus:"开放环境下监督信息的高效获取与鲁棒利用",
  topics,
  knownWork:["DPC","BUAL","EAOA","E²OAL","IFAL","FAIRFAL"],
  preferences:"优先方法、理论及有充分实验依据的研究；突出与已有工作和当前选题的联系。降低泛大模型资讯、单纯应用论文和仅提及关键词的论文优先级。",
  excluded:"企业风险预警、金融风险、业务项目；不以这些内容推断研究兴趣。"
};
