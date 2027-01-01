import type { ReactNode } from 'react';
import { FormControlType } from '@/spec';
import type { FormControl } from '@/spec/types';
import { ContainerFrame, type FrameProps, IframeFrame, SheetFrame, TabsFrame } from './containers';

/** 容器类控件（容器 / 标签页 / 子表 / 网页嵌入）的内容区。不是容器返回 null。 */
export function containerFrame(control: FormControl, design: boolean, renderGrid?: FrameProps['renderGrid']): ReactNode {
  const props: FrameProps = { control, design, renderGrid };
  switch (control.type) {
    case FormControlType.FormContainer:
      return <ContainerFrame {...props} />;
    case FormControlType.Tabs:
      return <TabsFrame {...props} />;
    case FormControlType.Sheet:
      return <SheetFrame {...props} />;
    case FormControlType.Iframe:
      return <IframeFrame {...props} />;
    default:
      return null;
  }
}
